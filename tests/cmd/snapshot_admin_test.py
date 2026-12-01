"""Snapshot commands changing or inspecting snapshots."""

import pytest

SNAPSHOT = {
    "snapshot": "snap-1",
    "state": "SUCCESS",
    "indices": ["logs"],
    "shards": {"total": 1, "failed": 0, "successful": 1},
}


def test_snapshot_create_without_body(run_esctl, fake_es):
    fake_es.on("PUT", "/_snapshot/backups/snap-1", {"accepted": True})

    result = run_esctl("snapshot", "create", "backups", "snap-1")

    assert result.code == 0, result.err
    assert result.json() == {"accepted": True}
    request = fake_es.last("PUT", "/_snapshot/backups/snap-1")
    assert request.query == {}
    assert request.body is None


def test_snapshot_create_with_body_and_wait(run_esctl, fake_es, body_file):
    fake_es.on("PUT", "/_snapshot/backups/snap-1", {"snapshot": SNAPSHOT})

    result = run_esctl(
        "snapshot",
        "create",
        "backups",
        "snap-1",
        "--wait",
        "--body",
        body_file({"indices": "logs", "include_global_state": False}),
    )

    assert result.code == 0, result.err
    request = fake_es.last("PUT", "/_snapshot/backups/snap-1")
    assert request.query == {"wait_for_completion": ["true"]}
    assert request.body == {"indices": "logs", "include_global_state": False}


def test_snapshot_delete(run_esctl, fake_es):
    fake_es.on("DELETE", "/_snapshot/backups/snap-1,snap-2", {"acknowledged": True})

    result = run_esctl("snapshot", "delete", "backups", "snap-1,snap-2")

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True}


def test_snapshot_restore_with_rename(run_esctl, fake_es, body_file):
    fake_es.on("POST", "/_snapshot/backups/snap-1/_restore", {"snapshot": {"snapshot": "snap-1"}})
    body = {"indices": "logs", "rename_pattern": "(.+)", "rename_replacement": "restored-$1"}

    result = run_esctl("snapshot", "restore", "backups", "snap-1", "--wait", "--body", body_file(body))

    assert result.code == 0, result.err
    request = fake_es.last("POST", "/_snapshot/backups/snap-1/_restore")
    assert request.query == {"wait_for_completion": ["true"]}
    assert request.body == body


def test_snapshot_restore_without_body(run_esctl, fake_es):
    fake_es.on("POST", "/_snapshot/backups/snap-1/_restore", {"accepted": True})

    result = run_esctl("snapshot", "restore", "backups", "snap-1")

    assert result.code == 0, result.err
    assert fake_es.last("POST", "/_snapshot/backups/snap-1/_restore").body is None


STATUS = {
    "snapshots": [
        {
            "snapshot": "snap-1",
            "repository": "backups",
            "state": "STARTED",
            "shards_stats": {"done": 1, "failed": 0, "total": 2},
            "stats": {"total": {"size_in_bytes": 1024}},
        }
    ]
}


@pytest.mark.parametrize(
    ("argv", "path"),
    [
        ((), "/_snapshot/_status"),
        (("backups",), "/_snapshot/backups/_status"),
        (("backups", "snap-1"), "/_snapshot/backups/snap-1/_status"),
    ],
)
def test_snapshot_status(run_esctl, fake_es, argv, path):
    fake_es.on("GET", path, STATUS)

    result = run_esctl("snapshot", "status", *argv, "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [
        {
            "Snapshot": "snap-1",
            "Repository": "backups",
            "State": "STARTED",
            "Shards Done": 1,
            "Shards Failed": 0,
            "Shards Total": 2,
            "Size In Bytes": 1024,
        }
    ]


def test_snapshot_status_without_running_snapshot(run_esctl, fake_es):
    fake_es.on("GET", "/_snapshot/_status", {"snapshots": []})

    result = run_esctl("snapshot", "status", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == []


@pytest.mark.parametrize(("argv", "indices"), [((), "*"), (("--indices", "logs"), "logs")])
def test_snapshot_clone(run_esctl, fake_es, argv, indices):
    fake_es.on("PUT", "/_snapshot/backups/snap-1/_clone/snap-2", {"acknowledged": True})

    result = run_esctl("snapshot", "clone", "backups", "snap-1", "snap-2", *argv)

    assert result.code == 0, result.err
    assert fake_es.last("PUT", "/_snapshot/backups/snap-1/_clone/snap-2").body == {"indices": indices}


def test_snapshot_show(run_esctl, fake_es):
    fake_es.on("GET", "/_snapshot/backups/snap-1", {"snapshots": [SNAPSHOT], "total": 1, "remaining": 0})

    result = run_esctl("snapshot", "show", "backups", "snap-1", "-f", "json")

    assert result.code == 0, result.err
    assert result.json()["State"] == "SUCCESS"
    assert result.json()["Shards"] == {"total": 1, "failed": 0, "successful": 1}


def test_snapshot_show_flattens_tables(run_esctl, fake_es):
    fake_es.on("GET", "/_snapshot/backups/snap-1", {"snapshots": [SNAPSHOT]})

    result = run_esctl("snapshot", "show", "backups", "snap-1", "--jmespath", "state", "-f", "value")

    assert result.code == 0, result.err
    assert result.out == "SUCCESS\n"
