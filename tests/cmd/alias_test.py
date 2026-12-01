"""The alias commands changing aliases: each one sends the expected request."""

import json

ACK = {"acknowledged": True}


def test_alias_add(run_esctl, fake_es):
    fake_es.on("PUT", "/logs/_alias/current", ACK)

    result = run_esctl("alias", "add", "logs", "current")

    assert result.code == 0, result.err
    assert fake_es.last("PUT", "/logs/_alias/current").body is None
    assert result.json() == ACK


def test_alias_add_with_a_filter(run_esctl, fake_es, tmp_path):
    body = {"filter": {"term": {"level": "error"}}, "is_write_index": False}
    path = tmp_path / "body.json"
    path.write_text(json.dumps(body))
    fake_es.on("PUT", "/logs-*/_alias/errors", ACK)

    result = run_esctl("alias", "add", "logs-*", "errors", "--body", str(path))

    assert result.code == 0, result.err
    assert fake_es.last("PUT", "/logs-*/_alias/errors").body == body


def test_alias_delete(run_esctl, fake_es):
    fake_es.on("DELETE", "/logs/_alias/current", ACK)

    result = run_esctl("alias", "delete", "logs", "current")

    assert result.code == 0, result.err
    assert result.json() == ACK


def test_alias_update(run_esctl, fake_es, tmp_path):
    body = {
        "actions": [
            {"remove": {"index": "logs-1", "alias": "current"}},
            {"add": {"index": "logs-2", "alias": "current"}},
        ]
    }
    path = tmp_path / "body.json"
    path.write_text(json.dumps(body))
    fake_es.on("POST", "/_aliases", ACK)

    result = run_esctl("alias", "update", "--body", str(path))

    assert result.code == 0, result.err
    assert fake_es.last("POST", "/_aliases").body == body
