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
