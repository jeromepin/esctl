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
