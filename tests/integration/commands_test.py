import json

import pytest

# Every command reading the cluster, with the arguments it requires
READ_COMMANDS = [
    ("alias", "list"),
    ("cat", "allocation"),
    ("cat", "plugins"),
    ("cat", "shards"),
    ("cat", "templates"),
    ("cat", "thread-pool"),
    ("cluster", "allocation", "explain"),
    ("cluster", "health"),
    ("cluster", "info"),
    ("cluster", "routing", "allocation", "enable"),
    ("cluster", "settings", "list"),
    ("cluster", "settings", "get", "cluster.routing.allocation.enable"),
    ("cluster", "stats"),
    ("index", "list"),
    ("index", "settings", "list"),
    ("logging", "get", "org.elasticsearch.discovery"),
    ("node", "exclude"),
    ("node", "hot-threads"),
    ("node", "list"),
    ("node", "stats"),
    ("raw", "/"),
    ("repository", "list"),
    ("task", "list"),
]


@pytest.mark.parametrize("argv", READ_COMMANDS, ids=" ".join)
def test_read_commands_succeed(run_esctl, index_name, argv):
    # Some commands need an index: an unassigned replica for `cluster allocation explain`, any index for `index settings list`
    assert run_esctl("raw", "-X", "PUT", f"/{index_name}").code == 0

    result = run_esctl(*argv)

    assert result.code == 0, result.err
    assert result.out


def test_migration_deprecations_need_elasticsearch(run_esctl, distribution):
    result = run_esctl("migration", "deprecations")

    if distribution == "opensearch":
        assert result.code == 1
        assert "This command needs Elasticsearch: the server has no /_migration/deprecations API" in result.err
    else:
        assert result.code == 0, result.err


def test_node_list_shows_the_master(run_esctl):
    # OpenSearch names the column `cluster_manager`
    result = run_esctl("node", "list", "-f", "json", "-c", "Master")

    assert result.code == 0, result.err
    assert result.json() == [{"Master": "*"}]


def test_index_lifecycle(run_esctl, index_name, tmp_path):
    configuration = tmp_path / "index.json"
    configuration.write_text(
        json.dumps({"settings": {"number_of_shards": 2}, "mappings": {"properties": {"msg": {"type": "text"}}}})
    )

    assert run_esctl("index", "create", index_name, "--configuration", str(configuration)).code == 0
    assert run_esctl("index", "settings", "set", index_name, "number_of_replicas", "0").code == 0
    assert run_esctl("raw", "-X", "PUT", f"/{index_name}/_doc/1?refresh=true", "-d", '{"msg": "hello"}').code == 0

    listed = run_esctl("index", "list", index_name, "-f", "json")
    assert [(index["Index"], index["Primary"], index["Replica"]) for index in listed.json()] == [(index_name, "2", "0")]

    settings = run_esctl("index", "settings", "get", index_name, "number_of_shards", "-f", "json")
    assert settings.json() == [
        {"Index": index_name, "Setting": "index.number_of_shards", "Value": "2", "Default": False}
    ]

    document = run_esctl("document", "get", index_name, "1", "--jmespath", "_source", "-f", "json")
    assert document.json() == {"Result": {"msg": "hello"}}

    assert run_esctl("index", "close", index_name).code == 0
    assert run_esctl("index", "list", index_name, "-f", "json").json()[0]["Status"] == "close"
    assert run_esctl("index", "open", index_name).code == 0

    copy = f"{index_name}-copy"
    assert run_esctl("index", "reindex", index_name, copy).code == 0
    assert run_esctl("raw", "-X", "POST", f"/{copy}/_refresh").code == 0
    assert run_esctl("raw", f"/{copy}/_count").json()["count"] == 1

    assert run_esctl("index", "delete", copy).code == 0
    # Not `cat shards <copy>`: OpenSearch 3 answers an empty list instead of a 404 for a missing index
    assert copy not in [index["Index"] for index in run_esctl("index", "list", "-f", "json").json()]


@pytest.mark.parametrize("persistency", ["--transient", "--persistent"])
def test_cluster_setting_round_trip(run_esctl, persistency):
    setting = "cluster.routing.allocation.enable"

    try:
        assert run_esctl("cluster", "settings", "set", setting, "primaries", persistency).code == 0
        got = run_esctl("cluster", "settings", "get", setting, "-f", "json").json()
        assert got[persistency.removeprefix("--").capitalize()] == "primaries"
    finally:
        assert run_esctl("cluster", "settings", "reset", setting, persistency).code == 0

    got = run_esctl("cluster", "settings", "get", setting, "-f", "json").json()
    assert got[persistency.removeprefix("--").capitalize()] is None


def test_logging_round_trip(run_esctl):
    logger = "org.elasticsearch.discovery"

    try:
        assert run_esctl("logging", "set", logger, "DEBUG", "--persistent").code == 0
        assert run_esctl("logging", "get", logger, "--persistent").out == f"logger.{logger} : DEBUG\n"
    finally:
        assert run_esctl("logging", "reset", logger, "--persistent").code == 0

    assert run_esctl("logging", "get", logger, "--persistent").out == f"logger.{logger} : \n"


def test_snapshot_repository(run_esctl, index_name):
    # The repository path must be under `path.repo`, set on the Elasticsearch node
    repository = f"{index_name}-repository"
    body = json.dumps({"type": "fs", "settings": {"location": repository}})
    assert run_esctl("raw", "-X", "PUT", f"/_snapshot/{repository}", "-d", body).code == 0

    try:
        assert run_esctl("raw", "-X", "PUT", f"/{index_name}").code == 0
        snapshot = f"/_snapshot/{repository}/snap-1?wait_for_completion=true"
        assert run_esctl("raw", "-X", "PUT", snapshot, "-d", json.dumps({"indices": index_name})).code == 0

        assert repository in run_esctl("repository", "list").out
        assert run_esctl("repository", "show", repository, "--jmespath", "type", "-f", "json").json() == {
            "Result": "fs"
        }
        assert run_esctl("repository", "verify", repository).code == 0
        snapshots = run_esctl("snapshot", "list", repository, "-f", "json").json()
        assert [(s["ID"], s["Status"]) for s in snapshots] == [("snap-1", "SUCCESS")]
    finally:
        run_esctl("raw", "-X", "DELETE", f"/_snapshot/{repository}/snap-1")
        run_esctl("raw", "-X", "DELETE", f"/_snapshot/{repository}")
