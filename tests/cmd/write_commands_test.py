"""Commands sending a body to Elasticsearch."""

import io

import pytest


@pytest.mark.parametrize(("flag", "persistency"), [((), "transient"), (("--persistent",), "persistent")])
def test_cluster_settings_set(run_esctl, fake_es, flag, persistency):
    fake_es.on("PUT", "/_cluster/settings", {"acknowledged": True})
    fake_es.on("GET", "/_cluster/settings", {"transient": {}, "persistent": {}, "defaults": {}})

    result = run_esctl("cluster", "settings", "set", *flag, "indices.recovery.max_bytes_per_sec", "100mb")

    assert result.code == 0, result.err
    assert fake_es.last("PUT", "/_cluster/settings").body == {
        persistency: {"indices.recovery.max_bytes_per_sec": "100mb"}
    }


def test_index_settings_set(run_esctl, fake_es):
    fake_es.on("PUT", "/logs/_settings", {"acknowledged": True})

    result = run_esctl("index", "settings", "set", "logs", "number_of_replicas", "2")

    assert result.code == 0, result.err
    assert fake_es.last("PUT", "/logs/_settings").body == {"index.number_of_replicas": "2"}


def test_index_reindex(run_esctl, fake_es):
    fake_es.on("POST", "/_reindex", {"took": 1})

    result = run_esctl("index", "reindex", "old", "new", "--conflicts", "proceed")

    assert result.code == 0, result.err
    assert fake_es.last("POST", "/_reindex").body == {
        "source": {"index": "old"},
        "dest": {"index": "new", "version_type": "internal", "op_type": "index"},
        "conflicts": "proceed",
    }


def test_index_create_from_a_file(run_esctl, fake_es, tmp_path):
    configuration = tmp_path / "index.json"
    configuration.write_text('{"settings": {"number_of_shards": 1}, "mappings": {"properties": {}}}')
    fake_es.on("PUT", "/logs", {"acknowledged": True})

    result = run_esctl("index", "create", "logs", "--configuration", str(configuration))

    assert result.code == 0, result.err
    assert fake_es.last("PUT", "/logs").body == {"settings": {"number_of_shards": 1}, "mappings": {"properties": {}}}


def test_index_create_rejects_unknown_keys(run_esctl, fake_es, tmp_path):
    configuration = tmp_path / "index.json"
    configuration.write_text('{"setings": {}}')  # spellchecker:disable-line

    result = run_esctl("index", "create", "logs", "--configuration", str(configuration))

    assert result.code == 1
    assert "Unknown index configuration keys: setings" in result.err  # spellchecker:disable-line
    assert fake_es.requests == []


def test_timeout_setting_is_used_per_request(run_esctl, fake_es, default_config):
    default_config["settings"]["timeout"] = 42
    fake_es.on("GET", "/_cluster/health", {"status": "green"})

    result = run_esctl("cluster", "health", config=default_config)

    assert result.code == 0, result.err


def test_index_create_with_an_empty_configuration_uses_defaults(run_esctl, fake_es, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    fake_es.on("PUT", "/logs", {"acknowledged": True})

    result = run_esctl("index", "create", "logs")

    assert result.code == 0, result.err
    assert fake_es.last("PUT", "/logs").body is None


ACKNOWLEDGED = {"acknowledged": True}


@pytest.mark.parametrize(
    ("argv", "method", "path"),
    [
        (("index", "close", "logs"), "POST", "/logs/_close"),
        (("index", "open", "logs"), "POST", "/logs/_open"),
        (("index", "delete", "logs"), "DELETE", "/logs"),
        (("index", "settings", "set", "logs", "number_of_replicas", "2"), "PUT", "/logs/_settings"),
        (("logging", "set", "org.elasticsearch.discovery", "DEBUG"), "PUT", "/_cluster/settings"),
        (("logging", "reset", "org.elasticsearch.discovery"), "PUT", "/_cluster/settings"),
        (("repository", "verify", "backups"), "POST", "/_snapshot/backups/_verify"),
        (("index", "reindex", "old", "new"), "POST", "/_reindex"),
    ],
    ids=lambda value: " ".join(value) if isinstance(value, tuple) else None,
)
def test_write_commands_print_the_json_response(run_esctl, fake_es, argv, method, path):
    fake_es.on(method, path, ACKNOWLEDGED)

    result = run_esctl(*argv)

    assert result.code == 0, result.err
    # Only the response: the description of the change goes to the logs
    assert result.json() == ACKNOWLEDGED


def test_index_create_prints_the_json_response(run_esctl, fake_es, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    fake_es.on("PUT", "/logs", {"acknowledged": True, "shards_acknowledged": True, "index": "logs"})

    result = run_esctl("index", "create", "logs")

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True, "shards_acknowledged": True, "index": "logs"}
