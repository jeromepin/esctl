"""esctl talks to OpenSearch with elasticsearch-py, through `OpenSearchCompatibleNode`."""

import pytest

COMPATIBILITY_MEDIA_TYPE = "application/vnd.elasticsearch+json; compatible-with=8"
HEALTH = {"cluster_name": "c", "status": "green"}
SETTINGS = {"transient": {}, "persistent": {}, "defaults": {}}


@pytest.fixture
def opensearch(fake_es):
    fake_es.opensearch = True
    return fake_es


def test_read_commands_work_on_opensearch(run_esctl, opensearch):
    opensearch.on("GET", "/_cluster/health", HEALTH)

    result = run_esctl("cluster", "health", "-f", "json")

    assert result.code == 0, result.err
    assert result.json()["status"] == "green"


def test_requests_refused_by_opensearch_are_sent_again_as_plain_json(run_esctl, opensearch):
    opensearch.on("PUT", "/_cluster/settings", {"acknowledged": True})
    opensearch.on("GET", "/_cluster/settings", SETTINGS)

    result = run_esctl("cluster", "settings", "set", "cluster.routing.allocation.enable", "none")

    assert result.code == 0, result.err
    puts = [r for r in opensearch.requests if r.method == "PUT"]
    assert [r.headers["content-type"] for r in puts] == [COMPATIBILITY_MEDIA_TYPE, "application/json"]
    assert puts[0].body == puts[1].body == {"transient": {"cluster.routing.allocation.enable": "none"}}
    # Once OpenSearch is recognized, every request is plain JSON
    assert opensearch.last("GET", "/_cluster/settings").headers["accept"] == "application/json"


def test_elasticsearch_requests_keep_the_compatibility_media_types(run_esctl, fake_es):
    fake_es.on("PUT", "/_cluster/settings", {"acknowledged": True})
    fake_es.on("GET", "/_cluster/settings", SETTINGS)

    result = run_esctl("cluster", "settings", "set", "cluster.routing.allocation.enable", "none")

    assert result.code == 0, result.err
    assert [r.method for r in fake_es.requests] == ["PUT", "GET"]
    assert fake_es.last("PUT", "/_cluster/settings").headers["content-type"] == COMPATIBILITY_MEDIA_TYPE
    assert fake_es.last("GET", "/_cluster/settings").headers["accept"] == COMPATIBILITY_MEDIA_TYPE


@pytest.mark.parametrize(
    ("argv", "path"),
    [
        (("migration", "deprecations"), "/_migration/deprecations"),
        (("users", "get"), "/_security/user"),
        (("roles", "get"), "/_security/role"),
    ],
)
def test_elasticsearch_only_commands_explain_why_they_fail_on_opensearch(run_esctl, opensearch, argv, path):
    error = f"no handler found for uri [{path}] and method [GET]"
    opensearch.on("GET", path, {"error": error, "status": 400}, status=400)

    result = run_esctl(*argv)

    assert result.code == 1
    assert f"This command needs Elasticsearch: the server has no {path} API" in result.err


def test_node_list_shows_the_opensearch_cluster_manager(run_esctl, opensearch):
    opensearch.on("GET", "/_cat/nodes", [{"ip": "10.0.0.1", "name": "n1", "cluster_manager": "*"}])

    result = run_esctl("node", "list", "-f", "json", "-c", "Name", "-c", "Master")

    assert result.code == 0, result.err
    assert result.json() == [{"Name": "n1", "Master": "*"}]


@pytest.mark.parametrize(
    ("argv", "path"), [(("users", "get"), "/_security/user"), (("roles", "get"), "/_security/role")]
)
def test_security_commands_explain_disabled_elasticsearch_security(run_esctl, fake_es, argv, path):
    # Not OpenSearch: Elasticsearch has no security API when its security is disabled, and says so with its product header
    fake_es.on("GET", path, {"error": f"no handler found for uri [{path}] and method [GET]", "status": 400}, status=400)

    result = run_esctl(*argv)

    assert result.code == 1
    assert (
        f"This command needs the Elasticsearch security features, disabled on this cluster (`xpack.security.enabled`): the server has no {path} API"
        in result.err
    )
    assert "OpenSearch" not in result.err


def test_other_bad_requests_are_not_reported_as_missing_apis(run_esctl, opensearch):
    error = {"type": "illegal_argument_exception", "reason": "bad username"}
    opensearch.on("GET", "/_security/user", {"error": error, "status": 400}, status=400)

    result = run_esctl("users", "get")

    assert result.code == 1
    assert "illegal_argument_exception" in result.err
    assert "This command needs" not in result.err
