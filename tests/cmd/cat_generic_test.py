"""The `cat` commands built on EsctlCat."""

import pytest

ROWS = [{"a.b": "1", "c": "x"}]

# (argv, path of the API, query added by the positional argument)
CAT_COMMANDS = [
    (("cat", "aliases"), "/_cat/aliases", {}),
    (("cat", "aliases", "logs*"), "/_cat/aliases/logs*", {}),
    (("cat", "count"), "/_cat/count", {}),
    (("cat", "count", "logs"), "/_cat/count/logs", {}),
    (("cat", "fielddata"), "/_cat/fielddata", {}),
    (("cat", "fielddata", "message"), "/_cat/fielddata/message", {}),
    (("cat", "indices"), "/_cat/indices", {}),
    (("cat", "indices", "logs*"), "/_cat/indices/logs*", {}),
    (("cat", "master"), "/_cat/master", {}),
    (("cat", "nodeattrs"), "/_cat/nodeattrs", {}),
    (("cat", "nodes"), "/_cat/nodes", {}),
    (("cat", "pending-tasks"), "/_cat/pending_tasks", {}),
    (("cat", "recovery"), "/_cat/recovery", {}),
    (("cat", "recovery", "logs"), "/_cat/recovery/logs", {}),
    (("cat", "repositories"), "/_cat/repositories", {}),
    (("cat", "segments"), "/_cat/segments", {}),
    (("cat", "segments", "logs"), "/_cat/segments/logs", {}),
    (("cat", "snapshots"), "/_cat/snapshots", {}),
    (("cat", "snapshots", "backups"), "/_cat/snapshots/backups", {}),
    (("cat", "tasks"), "/_cat/tasks", {}),
    (("cat", "component-templates"), "/_cat/component_templates", {}),
    (("cat", "component-templates", "logs*"), "/_cat/component_templates/logs*", {}),
]


@pytest.mark.parametrize(("argv", "path", "query"), CAT_COMMANDS, ids=[" ".join(c[0]) for c in CAT_COMMANDS])
def test_cat_commands(run_esctl, fake_es, argv, path, query):
    fake_es.on("GET", path, ROWS)

    result = run_esctl(*argv, "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [{"A B": "1", "C": "x"}]
    assert fake_es.last("GET", path).query == {"format": ["json"], **query}


def test_cat_commands_pass_headers_and_sort(run_esctl, fake_es):
    fake_es.on("GET", "/_cat/indices/logs", ROWS)

    result = run_esctl("cat", "indices", "logs", "--headers", "index,docs.count", "--sort", "docs.count:desc")

    assert result.code == 0, result.err
    assert fake_es.last("GET", "/_cat/indices/logs").query == {
        "format": ["json"],
        "h": ["index,docs.count"],
        "s": ["docs.count:desc"],
    }


def test_cat_component_templates_needs_elasticsearch(run_esctl, fake_es):
    fake_es.opensearch = True
    error = "no handler found for uri [/_cat/component_templates] and method [GET]"
    fake_es.on("GET", "/_cat/component_templates", {"error": error, "status": 400}, status=400)

    result = run_esctl("cat", "component-templates")

    assert result.code == 1
    assert "This command needs Elasticsearch: the server has no /_cat/component_templates API" in result.err


def test_cat_snapshots_asks_opensearch_for_a_repository(run_esctl, fake_es):
    fake_es.opensearch = True
    # As OpenSearch answers it
    cause = {"type": "action_request_validation_exception", "reason": "Validation Failed: 1: repository is missing;"}
    error = {"root_cause": [cause], **cause}
    fake_es.on("GET", "/_cat/snapshots", {"error": error, "status": 400}, status=400)

    result = run_esctl("cat", "snapshots")

    assert result.code == 1
    assert "OpenSearch lists the snapshots of one repository at a time" in result.err
