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

import yaml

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
            result.extend(
                {
                    "method": route_method,
                    "path": route_path,
                    "query": sorted({p["name"] for p in parameters if p.get("in") == "query"}),
                    "body": "requestBody" in operation,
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
        else:
            merged[key] = operation
    return sorted(merged.values(), key=lambda o: (o["path"], o["method"]))


def main(product: str, source: str) -> None:
    raw = read(source)
    spec = json.loads(raw) if raw.lstrip().startswith(b"{") else yaml.safe_load(raw)
    compact = {
        "source": source if source.startswith("https://") else Path(source).name,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "version": spec["info"].get("x-api-version") or spec["info"].get("version"),
        "operations": operations(spec),
    }
    output = OUTPUT / f"{product}.json"
    output.write_text(json.dumps(compact, indent=1) + "\n")
    print(f"{output}: {len(compact['operations'])} operations")  # noqa: T201


if __name__ == "__main__":
    main(*sys.argv[1:])
