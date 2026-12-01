"""The `cluster`, `node` and `task` commands built on EsctlShowJson and EsctlAction."""

import io

import pytest

NODE_ID = "Xggkx0fORHO_vgJ-WBp0bw"  # spellchecker:disable-line


def test_cluster_pending_tasks(run_esctl, fake_es):
    task = {"insert_order": 101, "priority": "URGENT", "source": "create-index [logs]", "time_in_queue": "86ms"}
    fake_es.on("GET", "/_cluster/pending_tasks", {"tasks": [{**task, "executing": True, "time_in_queue_millis": 86}]})

    result = run_esctl("cluster", "pending-tasks", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [
        {
            "Insert Order": 101,
            "Priority": "URGENT",
            "Source": "create-index [logs]",
            "Time In Queue": "86ms",
            "Executing": True,
        }
    ]


def test_cluster_remote_info_keeps_the_cluster_aliases(run_esctl, fake_es):
    fake_es.on("GET", "/_remote/info", {"remote_eu": {"connected": True, "mode": "sniff"}})

    result = run_esctl("cluster", "remote-info", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == {"remote_eu": {"connected": True, "mode": "sniff"}}


def test_cluster_reroute_without_body(run_esctl, fake_es):
    fake_es.on("POST", "/_cluster/reroute", {"acknowledged": True})

    result = run_esctl("cluster", "reroute", "--retry-failed", "--dry-run", "--metric", "none")

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True}
    request = fake_es.last("POST", "/_cluster/reroute")
    assert request.query == {"retry_failed": ["true"], "dry_run": ["true"], "metric": ["none"]}
    assert request.body is None


def test_cluster_reroute_sends_the_commands(run_esctl, fake_es, monkeypatch):
    commands = {"commands": [{"move": {"index": "logs", "shard": 0, "from_node": "a", "to_node": "b"}}]}
    monkeypatch.setattr(
        "sys.stdin",
        io.StringIO('{"commands": [{"move": {"index": "logs", "shard": 0, "from_node": "a", "to_node": "b"}}]}'),
    )
    fake_es.on("POST", "/_cluster/reroute", {"acknowledged": True})

    result = run_esctl("cluster", "reroute", "--body", "-", "--explain")

    assert result.code == 0, result.err
    request = fake_es.last("POST", "/_cluster/reroute")
    assert request.query == {"explain": ["true"]}
    assert request.body == commands


@pytest.mark.parametrize(
    ("flag", "query"),
    [
        (("--node-names", "n1,n2"), {"node_names": ["n1,n2"]}),
        (("--node-ids", "id1", "--timeout", "10s"), {"node_ids": ["id1"], "timeout": ["10s"]}),
    ],
)
def test_cluster_voting_exclusions_add(run_esctl, fake_es, flag, query):
    fake_es.on("POST", "/_cluster/voting_config_exclusions", "", content_type="text/plain")

    result = run_esctl("cluster", "voting-exclusions", "add", *flag)

    assert result.code == 0, result.err
    assert fake_es.last("POST", "/_cluster/voting_config_exclusions").query == query


def test_cluster_voting_exclusions_add_needs_nodes(run_esctl):
    result = run_esctl("cluster", "voting-exclusions", "add")

    assert result.code == 2
    assert "one of the arguments --node-names --node-ids is required" in result.err


@pytest.mark.parametrize(("flag", "query"), [((), {}), (("--no-wait-for-removal",), {"wait_for_removal": ["false"]})])
def test_cluster_voting_exclusions_clear(run_esctl, fake_es, flag, query):
    fake_es.on("DELETE", "/_cluster/voting_config_exclusions", "", content_type="text/plain")

    result = run_esctl("cluster", "voting-exclusions", "clear", *flag)

    assert result.code == 0, result.err
    assert fake_es.last("DELETE", "/_cluster/voting_config_exclusions").query == query


@pytest.mark.parametrize(
    ("argv", "path"),
    [
        (("node", "info"), "/_nodes"),
        (("node", "info", "--node", "n1", "--metric", "jvm"), "/_nodes/n1/jvm"),
        (("node", "usage"), "/_nodes/usage"),
        (("node", "usage", "--node", "n1", "--metric", "rest_actions"), "/_nodes/n1/usage/rest_actions"),
    ],
)
def test_node_info_and_usage_keep_node_ids(run_esctl, fake_es, argv, path):
    fake_es.on("GET", path, {"_nodes": {"total": 1}, "cluster_name": "c", "nodes": {NODE_ID: {"jvm": {"pid": 7}}}})

    table = run_esctl(*argv, "-f", "value", "-c", f"{NODE_ID} Jvm Pid")
    json_ = run_esctl(*argv, "-f", "json")

    assert table.code == 0, table.err
    assert table.out == "7\n"
    assert json_.json() == {NODE_ID: {"jvm": {"pid": 7}}}


def test_node_reload_secure_settings(run_esctl, fake_es):
    fake_es.on("POST", "/_nodes/n1/reload_secure_settings", {"_nodes": {"total": 1, "successful": 1, "failed": 0}})

    result = run_esctl("node", "reload-secure-settings", "--node", "n1")

    assert result.code == 0, result.err
    assert result.json()["_nodes"]["successful"] == 1
    assert fake_es.last("POST", "/_nodes/n1/reload_secure_settings").body is None


def test_node_reload_secure_settings_reads_the_password_from_stdin(run_esctl, fake_es, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO("s3cret\n"))
    fake_es.on("POST", "/_nodes/reload_secure_settings", {"_nodes": {}})

    result = run_esctl("node", "reload-secure-settings", "--password-from-stdin")

    assert result.code == 0, result.err
    assert fake_es.last("POST", "/_nodes/reload_secure_settings").body == {"secure_settings_password": "s3cret"}


def test_task_show(run_esctl, fake_es):
    task = {"completed": True, "task": {"node": "n1", "id": 1, "action": "indices:data/write/reindex"}}
    fake_es.on("GET", "/_tasks/n1:1", task)

    result = run_esctl("task", "show", "n1:1", "--wait-for-completion", "--timeout", "10s", "-f", "json")

    assert result.code == 0, result.err
    assert result.json()["Completed"] is True
    assert fake_es.last("GET", "/_tasks/n1:1").query == {"wait_for_completion": ["true"], "timeout": ["10s"]}


def test_task_show_flattens_tables(run_esctl, fake_es):
    fake_es.on("GET", "/_tasks/n1:1", {"completed": False, "task": {"action": "indices:data/write/reindex"}})

    result = run_esctl("task", "show", "n1:1", "-f", "value", "-c", "Task Action")

    assert result.code == 0, result.err
    assert result.out == "indices:data/write/reindex\n"


def test_task_ids_starting_with_a_dash_are_given_after_a_double_dash(run_esctl, fake_es):
    # Task IDs start with the node ID, which can start with a dash
    fake_es.on("GET", "/_tasks/-n1:7", {"completed": True, "task": {}})

    result = run_esctl("task", "show", "-f", "json", "--", "-n1:7")

    assert result.code == 0, result.err
    assert result.json()["Completed"] is True


@pytest.mark.parametrize("task_id", [[], [""]])
def test_task_cancel_needs_a_filter(run_esctl, fake_es, task_id):
    result = run_esctl("task", "cancel", *task_id)

    assert result.code == 1
    assert "Give a task ID, --actions or --nodes, or --all" in result.err
    assert fake_es.requests == []


def test_task_cancel_all(run_esctl, fake_es):
    fake_es.on("POST", "/_tasks/_cancel", {"nodes": {}})

    result = run_esctl("task", "cancel", "--all")

    assert result.code == 0, result.err
    assert fake_es.last("POST", "/_tasks/_cancel").query == {}
