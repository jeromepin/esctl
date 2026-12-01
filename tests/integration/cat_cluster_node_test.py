import pytest

# Commands reading the cluster, with an index created beforehand for the ones listing indices, shards or segments
READ_COMMANDS = [
    ("cat", "aliases"),
    ("cat", "count"),
    ("cat", "fielddata"),
    ("cat", "health"),
    ("cat", "indices"),
    ("cat", "master"),
    ("cat", "nodeattrs"),
    ("cat", "nodes"),
    ("cat", "pending-tasks"),
    ("cat", "recovery"),
    ("cat", "repositories"),
    ("cat", "segments"),
    ("cat", "tasks"),
    ("cluster", "pending-tasks"),
    ("cluster", "remote-info"),
    ("cluster", "state", "--metric", "metadata"),
    ("node", "info"),
    ("node", "usage"),
]


@pytest.mark.parametrize("argv", READ_COMMANDS, ids=" ".join)
def test_read_commands_succeed(run_esctl, index_name, argv):
    assert run_esctl("raw", "-X", "PUT", f"/{index_name}").code == 0

    result = run_esctl(*argv, "-f", "json")

    assert result.code == 0, result.err


def test_cat_indices_lists_an_index_with_its_documents(run_esctl, index_name):
    assert run_esctl("raw", "-X", "PUT", f"/{index_name}/_doc/1?refresh=true", "-d", '{"msg": "hello"}').code == 0

    result = run_esctl("cat", "indices", index_name, "--headers", "index,docs.count", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [{"Index": index_name, "Docs Count": "1"}]


def test_cat_count(run_esctl, index_name):
    assert run_esctl("raw", "-X", "PUT", f"/{index_name}/_doc/1?refresh=true", "-d", '{"msg": "hello"}').code == 0

    result = run_esctl("cat", "count", index_name, "--headers", "count", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [{"Count": "1"}]


def test_cat_snapshots(run_esctl, index_name, distribution):
    repository = f"{index_name}-repository"
    body = f'{{"type": "fs", "settings": {{"location": "{repository}"}}}}'
    assert run_esctl("raw", "-X", "PUT", f"/_snapshot/{repository}", "-d", body).code == 0

    try:
        of_repository = run_esctl("cat", "snapshots", repository, "-f", "json")
        of_all = run_esctl("cat", "snapshots", "-f", "json")
    finally:
        run_esctl("raw", "-X", "DELETE", f"/_snapshot/{repository}")

    assert of_repository.code == 0, of_repository.err
    assert of_repository.json() == []
    if distribution == "opensearch":
        assert of_all.code == 1
        assert "OpenSearch lists the snapshots of one repository at a time" in of_all.err
    else:
        assert of_all.code == 0, of_all.err


def test_cat_component_templates_need_elasticsearch(run_esctl, distribution):
    result = run_esctl("cat", "component-templates", "-f", "json")

    if distribution == "opensearch":
        assert result.code == 1
        assert "This command needs Elasticsearch: the server has no /_cat/component_templates API" in result.err
    else:
        assert result.code == 0, result.err


def test_node_info_is_keyed_by_node_id(run_esctl):
    node_id = run_esctl("raw", "/_nodes/_local").json()["nodes"].popitem()[0]

    result = run_esctl("node", "info", "--metric", "jvm", "-f", "json")

    assert result.code == 0, result.err
    assert list(result.json()) == [node_id]


def test_cluster_reroute_dry_run(run_esctl, index_name):
    assert run_esctl("raw", "-X", "PUT", f"/{index_name}").code == 0

    result = run_esctl("cluster", "reroute", "--dry-run", "--retry-failed", "--metric", "none")

    assert result.code == 0, result.err
    assert result.json()["acknowledged"] is True


def test_voting_exclusions_add_then_clear(run_esctl):
    try:
        # A node that doesn't exist: the cluster keeps its voting configuration
        added = run_esctl(
            "cluster", "voting-exclusions", "add", "--node-names", "esctl-nonexistent-node", "--timeout", "1s"
        )
        assert added.code == 0, added.err
    finally:
        cleared = run_esctl("cluster", "voting-exclusions", "clear", "--no-wait-for-removal")
        assert cleared.code == 0, cleared.err


def test_node_reload_secure_settings(run_esctl):
    result = run_esctl("node", "reload-secure-settings")

    assert result.code == 0, result.err
    assert result.json()["_nodes"]["failed"] == 0


def test_task_show_waits_for_a_background_reindex(run_esctl, index_name):
    assert run_esctl("raw", "-X", "PUT", f"/{index_name}/_doc/1?refresh=true", "-d", '{"msg": "hello"}').code == 0
    body = f'{{"source": {{"index": "{index_name}"}}, "dest": {{"index": "{index_name}-copy"}}}}'
    started = run_esctl("raw", "-X", "POST", "/_reindex?wait_for_completion=false", "-d", body)
    assert started.code == 0, started.err

    # After `--`: the task ID starts with the node ID, which can start with a dash
    result = run_esctl(
        "task", "show", "--wait-for-completion", "--timeout", "30s", "-f", "json", "--", started.json()["task"]
    )

    assert result.code == 0, result.err
    assert result.json()["Completed"] is True
    assert result.json()["Response"]["created"] == 1
