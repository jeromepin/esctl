"""Check the requests esctl sends against the API specifications of Elasticsearch and OpenSearch.

The unit tests' fake server checks every request it receives (tests/conftest.py): the method and the path must be a route of the
specification, and every query parameter must be one of the route's. On the routes of BODY_CHECKED, the body must match the
schema of the specification. The specifications are compact versions of the official ones (tests/api_specs, made by
scripts/update_api_specs.py).
"""

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator

SPECS = Path(__file__).parent / "api_specs"

# Accepted by every API of both products
COMMON_QUERY_PARAMETERS = frozenset({"error_trace", "filter_path", "human", "pretty"})

# Routes OpenSearch doesn't have: esctl wraps their calls in `elasticsearch_only()`, which explains it to the users.
# Checked against the specifications: Elasticsearch has them, OpenSearch doesn't.
ELASTICSEARCH_ONLY = frozenset(
    {
        ("GET", "/_migration/deprecations"),
        ("GET", "/_security/user"),
        ("GET", "/_security/user/{username}"),
        ("GET", "/_security/role"),
        ("GET", "/_security/role/{name}"),
        ("GET", "/_cat/component_templates"),
        ("GET", "/_cat/component_templates/{name}"),
        ("POST", "/{index}/_disk_usage"),
        ("GET", "/{index}/_field_usage_stats"),
        ("GET", "/_data_stream/{name}/_lifecycle"),
        ("PUT", "/_data_stream/{name}/_lifecycle"),
        ("DELETE", "/_data_stream/{name}/_lifecycle"),
        ("GET", "/{index}/_lifecycle/explain"),
        ("POST", "/_data_stream/_promote/{name}"),
        ("POST", "/_data_stream/_migrate/{name}"),
    }
)


# Routes whose request bodies esctl builds itself, instead of passing the users' `--body` on: their bodies are checked against the
# schemas of the specifications. scripts/update_api_specs.py keeps the schemas of these routes only.
BODY_CHECKED = frozenset(
    {
        # cluster settings set|reset, logging set|reset, node exclude, cluster routing allocation enable
        ("PUT", "/_cluster/settings"),
        # index settings set
        ("PUT", "/{index}/_settings"),
        # index reindex
        ("POST", "/_reindex"),
        # index create: the settings, mappings and aliases of the configuration file
        ("PUT", "/{index}"),
        # index analyze with a text
        ("GET", "/_analyze"),
        ("POST", "/_analyze"),
        ("GET", "/{index}/_analyze"),
        ("POST", "/{index}/_analyze"),
        # data-stream lifecycle set --data-retention
        ("PUT", "/_data_stream/{name}/_lifecycle"),
        # snapshot clone
        ("PUT", "/_snapshot/{repository}/{snapshot}/_clone/{target_snapshot}"),
    }
)


@dataclass(frozen=True)
class Correction:
    """A mistake of a specification, corrected before checking requests: at `pointer` of a route's body schema, `wrong` is `right`."""

    product: str
    method: str
    template: str
    pointer: tuple[str, ...]
    wrong: Any
    right: Any
    reason: str


# A test checks that each correction is still needed: remove it when the regenerated specification no longer has the mistake
CORRECTIONS = (
    *(
        Correction(
            "elasticsearch",
            "PUT",
            "/_cluster/settings",
            ("properties", persistency, "additionalProperties"),
            wrong={"type": "object"},
            right={},
            reason=(
                "Setting values are any JSON value (`UserDefinedValue` in the specification sources), rendered as objects in the "
                "OpenAPI output: the specification's own examples of this API send strings"
            ),
        )
        for persistency in ("persistent", "transient")
    ),
)


def corrected(product: str, operation: dict[str, Any]) -> dict[str, Any] | None:
    schema = operation.get("body_schema")
    if schema is None:
        return None
    for correction in CORRECTIONS:
        if (correction.product, correction.method, correction.template) == (
            product,
            operation["method"],
            operation["path"],
        ):
            *parents, last = correction.pointer
            node: Any = schema
            for key in parents:
                node = node[key]
            node[last] = correction.right
    return schema


@dataclass(frozen=True)
class Route:
    method: str
    template: str
    pattern: re.Pattern[str]
    # Literal path segments: the most specific route wins (`/_cat/health` over `/{index}/{type}`)
    literals: int
    query: frozenset[str]
    # The JSON Schema of the request body, for the routes of BODY_CHECKED
    body_schema: dict[str, Any] | None = None


@dataclass(frozen=True)
class Spec:
    product: str
    routes: tuple[Route, ...]
    # The component schemas the body schemas reference (`#/components/schemas/...`)
    schemas: dict[str, Any]

    def route(self, method: str, path: str) -> Route | None:
        """The most specific route of the specification matching the request, if any."""
        matching = [r for r in self.routes if r.method == method and r.pattern.fullmatch(path)]
        return max(matching, key=lambda r: r.literals, default=None)

    def violations(self, method: str, path: str, query: set[str], body: object = None) -> list[str]:
        route = self.route(method, path)
        if route is None:
            return [f"{method} {path} is not an API of {self.product}"]
        unknown = query - route.query - COMMON_QUERY_PARAMETERS
        if unknown:
            return [f"{method} {route.template} of {self.product} has no {', '.join(sorted(unknown))} query parameter"]
        if body is not None and route.body_schema is not None:
            return [
                f"{method} {route.template} of {self.product}: body {'.'.join(map(str, error.absolute_path)) or '(root)'}: {error.message}"
                for error in self.validator(route).iter_errors(body)
            ]
        return []

    def validator(self, route: Route) -> Validator:
        # The `#/components/schemas/...` references resolve in the same document
        return Draft202012Validator({**(route.body_schema or {}), "components": {"schemas": self.schemas}})


def compile_template(template: str) -> re.Pattern[str]:
    parts = re.split(r"(\{[^}]+\})", template)
    return re.compile("".join("[^/]+" if part.startswith("{") else re.escape(part) for part in parts))


@cache
def load(product: str) -> Spec:
    data = json.loads((SPECS / f"{product}.json").read_text())
    routes = tuple(
        Route(
            method=operation["method"],
            template=operation["path"],
            pattern=compile_template(operation["path"]),
            literals=sum(1 for segment in operation["path"].split("/") if segment and not segment.startswith("{")),
            query=frozenset(operation["query"]),
            body_schema=corrected(product, operation),
        )
        for operation in data["operations"]
    )
    return Spec(product, routes, data.get("schemas", {}))


def violations(method: str, path: str, query: set[str], body: object = None) -> list[str]:
    """What's wrong with a request: it must be an Elasticsearch API, and an OpenSearch one unless it's Elasticsearch-only."""
    elasticsearch = load("elasticsearch")
    problems = elasticsearch.violations(method, path, query, body)
    route = elasticsearch.route(method, path)
    if route is None or (route.method, route.template) not in ELASTICSEARCH_ONLY:
        problems += load("opensearch").violations(method, path, query, body)
    return problems
