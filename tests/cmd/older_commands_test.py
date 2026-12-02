"""Commands that had no test running them end to end: their requests are now checked against the API specifications too."""


def test_alias_list(run_esctl, fake_es):
    fake_es.on("GET", "/_cat/aliases/logs", [{"alias": "logs", "index": "logs-000001"}])

    result = run_esctl("alias", "list", "logs", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [{"Index": "logs-000001", "Alias": "logs"}]


def test_cat_allocation(run_esctl, fake_es):
    row = {
        "shards": "3",
        "disk.indices": "1mb",
        "disk.used": "10gb",
        "disk.avail": "90gb",
        "disk.total": "100gb",
        "disk.percent": "10",
        "host": "10.0.0.1",
        "ip": "10.0.0.1",
        "node": "n1",
    }
    fake_es.on("GET", "/_cat/allocation", [row])

    result = run_esctl("cat", "allocation", "-f", "json", "-c", "Shards", "-c", "Disk %", "-c", "Node")

    assert result.code == 0, result.err
    assert result.json() == [{"Shards": "3", "Disk %": "10", "Node": "n1"}]


def test_cat_plugins_are_sorted_by_node(run_esctl, fake_es):
    fake_es.on(
        "GET",
        "/_cat/plugins",
        [
            {"name": "n2", "component": "analysis-icu", "version": "9.4.10"},
            {"name": "n1", "component": "repository-s3", "version": "9.4.10"},
        ],
    )

    result = run_esctl("cat", "plugins", "-f", "json")

    assert result.code == 0, result.err
    assert [(p["node"], p["plugin"]) for p in result.json()] == [("n1", "repository-s3"), ("n2", "analysis-icu")]


def test_cat_templates(run_esctl, fake_es):
    fake_es.on(
        "GET", "/_cat/templates/logs*", [{"name": "logs", "index_patterns": "[logs-*]", "order": "0", "version": None}]
    )

    result = run_esctl("cat", "templates", "logs*", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [{"Name": "logs", "Index Patterns": "[logs-*]", "Order": "0", "Version": None}]


def test_index_list(run_esctl, fake_es):
    fake_es.on(
        "GET", "/_cat/indices/logs", [{"index": "logs", "health": "green", "status": "open", "pri": "1", "rep": "1"}]
    )

    result = run_esctl("index", "list", "logs", "-f", "json", "-c", "Index", "-c", "Health", "-c", "Primary")

    assert result.code == 0, result.err
    assert result.json() == [{"Index": "logs", "Health": "green", "Primary": "1"}]


def test_node_hot_threads(run_esctl, fake_es):
    fake_es.on("GET", "/_nodes/hot_threads", "::: {n1}\n   Hot threads", content_type="text/plain")

    result = run_esctl("node", "hot-threads", "--type", "wait")

    assert result.code == 0, result.err
    assert result.out == "::: {n1}\n   Hot threads\n"
    assert fake_es.last("GET", "/_nodes/hot_threads").query == {"type": ["wait"]}


def test_repository_list(run_esctl, fake_es):
    fake_es.on("GET", "/_cat/repositories", [{"id": "backups", "type": "fs"}])

    result = run_esctl("repository", "list", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [{"ID": "backups", "Type": "fs"}]
