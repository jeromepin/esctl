"""Turn the OpenAPI specifications of Elasticsearch and OpenSearch into the compact files of tests/api_specs.

The contract tests (tests/api_contract.py) check every request of the unit tests against them: method, path and query parameters.
The specifications are big (several MB): only the operations are kept.

Usage: uv run python scripts/update_api_specs.py <elasticsearch|opensearch> <path or URL of the OpenAPI file (JSON or YAML)>

Sources:
- Elasticsearch: https://github.com/elastic/elasticsearch-specification, `output/openapi/elasticsearch-openapi.json` of a version branch
- OpenSearch: https://github.com/opensearch-project/opensearch-api-specification/releases (`opensearch-openapi.yaml`)
"""

import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

# The routes whose request body schemas to keep
sys.path.insert(0, str(Path(__file__).parent.parent))
from tests.api_contract import BODY_CHECKED

METHODS = ("get", "put", "post", "delete", "head", "patch")
# The Elasticsearch specification gives one path per operation, and lists all of them in its description
OTHER_ROUTES = re.compile(r'operation-verb (\w+)">\w+</span>\s*<span class="operation-path">([^<]+)<')
OUTPUT = Path(__file__).parent.parent / "tests" / "api_specs"


def read(source: str) -> bytes:
    if source.startswith("https://"):
        with urllib.request.urlopen(source, timeout=60) as response:  # noqa: S310 - https only
            return response.read()
    return Path(source).expanduser().read_bytes()


def resolve(spec: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    """Follow a `$ref` to `#/components/...`."""
    while "$ref" in node:
        target: Any = spec
        for part in node["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        node = target
    return node


def body_schema(spec: dict[str, Any], operation: dict[str, Any]) -> dict[str, Any] | None:
    request_body = resolve(spec, operation["requestBody"]) if "requestBody" in operation else {}
    schema = request_body.get("content", {}).get("application/json", {}).get("schema")
    return None if schema is None else without_documentation(schema)


# Documentation in the schemas: not needed to validate bodies
DOCUMENTATION = frozenset({"description", "examples", "example", "externalDocs", "title"})


def without_documentation(node: object) -> object:
    if isinstance(node, dict):
        return {
            key: without_documentation(value)
            for key, value in node.items()
            if key not in DOCUMENTATION and not key.startswith("x-")
        }
    if isinstance(node, list):
        return [without_documentation(value) for value in node]
    return node


def referenced_schemas(spec: dict[str, Any], node: object, found: dict[str, Any]) -> dict[str, Any]:
    """The component schemas `node` references, directly or not."""
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
            name = ref.removeprefix("#/components/schemas/")
            if name not in found:
                found[name] = without_documentation(spec["components"]["schemas"][name])
                referenced_schemas(spec, found[name], found)
        for value in node.values():
            referenced_schemas(spec, value, found)
    elif isinstance(node, list):
        for value in node:
            referenced_schemas(spec, value, found)
    return found


def operations(spec: dict[str, Any]) -> list[dict[str, Any]]:
    result = []
    for path, item in spec["paths"].items():
        shared = [resolve(spec, p) for p in item.get("parameters", [])]
        for method in METHODS:
            operation = item.get(method)
            if not isinstance(operation, dict) or operation.get("x-version-removed"):
                continue
            parameters = shared + [resolve(spec, p) for p in operation.get("parameters", [])]
            routes = {(method.upper(), path)} | {
                (verb.upper(), other) for verb, other in OTHER_ROUTES.findall(operation.get("description", ""))
            }
            schema = body_schema(spec, operation)
            result.extend(
                {
                    "method": route_method,
                    "path": route_path,
                    "query": sorted({p["name"] for p in parameters if p.get("in") == "query"}),
                    "body": "requestBody" in operation,
                    **(
                        {"body_schema": schema}
                        if schema is not None and (route_method, route_path) in BODY_CHECKED
                        else {}
                    ),
                }
                for route_method, route_path in routes
            )
    # One entry per route: merged when several operations declare it
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for operation in result:
        key = (operation["method"], operation["path"])
        if key in merged:
            merged[key]["query"] = sorted(set(merged[key]["query"]) | set(operation["query"]))
            merged[key]["body"] = merged[key]["body"] or operation["body"]
            merged[key].setdefault("body_schema", operation.get("body_schema"))
        else:
            merged[key] = operation
    return sorted(merged.values(), key=lambda o: (o["path"], o["method"]))


def main(product: str, source: str) -> None:
    raw = read(source)
    spec = json.loads(raw) if raw.lstrip().startswith(b"{") else YAML(typ="safe").load(raw.decode())
    kept = operations(spec)
    compact = {
        "source": source if source.startswith("https://") else Path(source).name,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "version": spec["info"].get("x-api-version") or spec["info"].get("version"),
        "operations": kept,
        "schemas": dict(sorted(referenced_schemas(spec, [o.get("body_schema") for o in kept], {}).items())),
    }
    output = OUTPUT / f"{product}.json"
    output.write_text(json.dumps(compact, indent=1) + "\n")
    print(f"{output}: {len(compact['operations'])} operations")  # noqa: T201


if __name__ == "__main__":
    main(*sys.argv[1:])
