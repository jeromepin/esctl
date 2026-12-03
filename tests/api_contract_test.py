import json

import pytest

from tests import api_contract


@pytest.mark.parametrize(
    ("method", "path", "query", "expected"),
    [
        ("GET", "/_cluster/health", set(), []),
        ("GET", "/_cat/nodes", {"format", "h", "s", "pretty"}, []),
        ("GET", "/logs/_settings", {"flat_settings"}, []),
        ("GET", "/_cluster/health", {"nope"}, ["GET /_cluster/health of elasticsearch has no nope query parameter"]),
        ("POST", "/_cluster/health", set(), ["POST /_cluster/health is not an API of elasticsearch"]),
        ("GET", "/_nope/x", set(), ["GET /_nope/x is not an API of elasticsearch"]),
        # Elasticsearch-only: not checked against OpenSearch
        ("GET", "/_migration/deprecations", set(), []),
    ],
)
def test_requests_are_checked_against_both_specifications(method, path, query, expected):
    problems = api_contract.violations(method, path, query)

    assert [p for p in problems if "elasticsearch" in p] == expected
    # Not Elasticsearch-only: OpenSearch must have it too
    assert len([p for p in problems if "opensearch" in p]) == len(expected)


def test_the_most_specific_route_wins():
    # `/_cat/health` also matches `/{index}/{id}`-like routes
    route = api_contract.load("elasticsearch").route("GET", "/_cat/health")

    assert route is not None
    assert route.template == "/_cat/health"


@pytest.mark.parametrize(("method", "template"), sorted(api_contract.ELASTICSEARCH_ONLY))
def test_elasticsearch_only_routes_are_only_in_elasticsearch(method, template):
    # Keeps the list true: a route OpenSearch gains must be removed from it, so that it's checked against OpenSearch too
    def has(product: str) -> bool:
        return any(r.method == method and r.template == template for r in api_contract.load(product).routes)

    assert has("elasticsearch")
    assert not has("opensearch")


@pytest.mark.parametrize(
    "correction", api_contract.CORRECTIONS, ids=lambda c: f"{c.product} {c.method} {c.template} {'/'.join(c.pointer)}"
)
def test_specification_corrections_are_still_needed(correction):
    # Read the stored specification, without the corrections
    data = json.loads((api_contract.SPECS / f"{correction.product}.json").read_text())
    operation = next(
        o for o in data["operations"] if (o["method"], o["path"]) == (correction.method, correction.template)
    )
    node = operation["body_schema"]
    for key in correction.pointer:
        node = node[key]

    assert node == correction.wrong, f"the specification was fixed: remove the correction ({correction.reason})"


@pytest.mark.parametrize(
    ("method", "path", "body", "expected"),
    [
        ("PUT", "/_cluster/settings", {"persistent": {"indices.recovery.max_bytes_per_sec": "50mb"}}, []),
        ("POST", "/_reindex", {"source": {"index": "a"}, "dest": {"index": "b"}}, []),
        ("POST", "/_reindex", {"source": {"index": "a"}}, ["'dest' is a required property"]),
        ("PUT", "/_cluster/settings", {"persistent": "nope"}, ["'nope' is not of type 'object'"]),
    ],
)
def test_bodies_built_by_esctl_are_checked_against_the_schemas(method, path, body, expected):
    problems = api_contract.violations(method, path, set(), body)

    for message in expected:
        assert any(message in problem for problem in problems), problems
    if not expected:
        assert problems == []


def test_body_checked_routes_have_a_schema():
    for method, template in api_contract.BODY_CHECKED:
        products = (
            ["elasticsearch"]
            if (method, template) in api_contract.ELASTICSEARCH_ONLY
            else ["elasticsearch", "opensearch"]
        )
        for product in products:
            route = next(r for r in api_contract.load(product).routes if (r.method, r.template) == (method, template))
            assert route.body_schema is not None, f"{product} {method} {template}"
