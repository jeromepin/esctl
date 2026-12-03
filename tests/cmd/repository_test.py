import json

import pytest

BODY = {"type": "fs", "settings": {"location": "/mnt/backups"}}


@pytest.mark.parametrize(("argv", "query"), [((), {"verify": ["true"]}), (("--no-verify",), {"verify": ["false"]})])
def test_repository_create(run_esctl, fake_es, tmp_path, argv, query):
    fake_es.on("PUT", "/_snapshot/backups", {"acknowledged": True})
    body = tmp_path / "repository.json"
    body.write_text(json.dumps(BODY))

    result = run_esctl("repository", "create", "backups", "--body", str(body), *argv)

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True}
    request = fake_es.last("PUT", "/_snapshot/backups")
    assert request.query == query
    assert request.body == BODY


def test_repository_create_reads_the_body_from_stdin(run_esctl, fake_es, monkeypatch):
    import io  # noqa: PLC0415

    fake_es.on("PUT", "/_snapshot/backups", {"acknowledged": True})
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(BODY)))

    result = run_esctl("repository", "create", "backups")

    assert result.code == 0, result.err
    assert fake_es.last("PUT", "/_snapshot/backups").body == BODY


def test_repository_delete(run_esctl, fake_es):
    fake_es.on("DELETE", "/_snapshot/backups", {"acknowledged": True})

    result = run_esctl("repository", "delete", "backups")

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True}


def test_repository_cleanup(run_esctl, fake_es):
    fake_es.on("POST", "/_snapshot/backups/_cleanup", {"results": {"deleted_bytes": 10, "deleted_blobs": 2}})

    result = run_esctl("repository", "cleanup", "backups")

    assert result.code == 0, result.err
    assert result.json() == {"results": {"deleted_bytes": 10, "deleted_blobs": 2}}
    assert fake_es.last("POST", "/_snapshot/backups/_cleanup").body is None
