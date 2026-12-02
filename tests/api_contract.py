"""Check the requests esctl sends against the API specifications of Elasticsearch and OpenSearch.

The unit tests' fake server checks every request it receives (tests/conftest.py): the method and the path must be a route of the
specification, and every query parameter must be one of the route's. The specifications are compact versions of the official ones
(tests/api_specs, made by scripts/update_api_specs.py).

Request bodies are not checked: most of them come from the users (`--body`).
"""

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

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


@dataclass(frozen=True)
class Route:
    method: str
    template: str
    pattern: re.Pattern[str]
    # Literal path segments: the most specific route wins (`/_cat/health` over `/{index}/{type}`)
    literals: int
    query: frozenset[str]


@dataclass(frozen=True)
class Spec:
    product: str
    routes: tuple[Route, ...]

    def route(self, method: str, path: str) -> Route | None:
        """The most specific route of the specification matching the request, if any."""
        matching = [r for r in self.routes if r.method == method and r.pattern.fullmatch(path)]
        return max(matching, key=lambda r: r.literals, default=None)

    def violations(self, method: str, path: str, query: set[str]) -> list[str]:
        route = self.route(method, path)
        if route is None:
            return [f"{method} {path} is not an API of {self.product}"]
        unknown = query - route.query - COMMON_QUERY_PARAMETERS
        if unknown:
            return [f"{method} {route.template} of {self.product} has no {', '.join(sorted(unknown))} query parameter"]
        return []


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
        )
        for operation in data["operations"]
    )
    return Spec(product, routes)


def violations(method: str, path: str, query: set[str]) -> list[str]:
    """What's wrong with a request: it must be an Elasticsearch API, and an OpenSearch one unless it's Elasticsearch-only."""
    elasticsearch = load("elasticsearch")
    problems = elasticsearch.violations(method, path, query)
    route = elasticsearch.route(method, path)
    if route is None or (route.method, route.template) not in ELASTICSEARCH_ONLY:
        problems += load("opensearch").violations(method, path, query)
    return problems
