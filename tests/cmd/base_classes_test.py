"""The base classes of the commands, through one command each: EsctlCat (`cat health`), EsctlShowJson (`cluster state`),
EsctlAction (`task cancel`)."""

import argparse
import io

import pytest

HEALTH = [{"epoch": "1", "cluster": "c", "status": "green", "node.total": "3"}]
STATE = {"cluster_name": "c", "metadata": {"indices": {"logs": {"state": "open"}}}}


def test_cat_commands_show_every_column_returned(run_esctl, fake_es):
    fake_es.on("GET", "/_cat/health", HEALTH)

    result = run_esctl("cat", "health", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [{"Epoch": "1", "Cluster": "c", "Status": "green", "Node Total": "3"}]
    assert fake_es.last("GET", "/_cat/health").query == {"format": ["json"]}


def test_cat_commands_pass_the_headers_and_the_sort(run_esctl, fake_es):
    fake_es.on("GET", "/_cat/health", [{"status": "green"}])

    result = run_esctl("cat", "health", "--headers", "status", "--sort", "status:desc", "-f", "json")

    assert result.code == 0, result.err
    assert fake_es.last("GET", "/_cat/health").query == {"format": ["json"], "h": ["status"], "s": ["status:desc"]}


def test_cat_commands_without_rows(run_esctl, fake_es):
    fake_es.on("GET", "/_cat/health", [])

    result = run_esctl("cat", "health", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == []


def test_show_json_commands_flatten_tables(run_esctl, fake_es):
    fake_es.on("GET", "/_cluster/state", STATE)

    result = run_esctl("cluster", "state", "-f", "value")

    assert result.code == 0, result.err
    assert result.out.splitlines() == ["c", "open"]


def test_show_json_commands_keep_json_as_is(run_esctl, fake_es):
    fake_es.on("GET", "/_cluster/state/metadata/logs", STATE)

    result = run_esctl("cluster", "state", "--metric", "metadata", "--index", "logs", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == {"Cluster Name": "c", "Metadata": {"indices": {"logs": {"state": "open"}}}}


def test_show_json_commands_query_the_response_with_jmespath(run_esctl, fake_es):
    fake_es.on("GET", "/_cluster/state", STATE)

    result = run_esctl("cluster", "state", "--jmespath", "metadata.indices.logs.state", "-f", "value")

    assert result.code == 0, result.err
    assert result.out == "open\n"


def test_action_commands_print_the_json_response(run_esctl, fake_es):
    fake_es.on("POST", "/_tasks/n1:1/_cancel", {"nodes": {}})

    result = run_esctl("task", "cancel", "n1:1")

    assert result.code == 0, result.err
    assert result.json() == {"nodes": {}}


def test_action_commands_pass_their_options(run_esctl, fake_es):
    fake_es.on("POST", "/_tasks/_cancel", {"nodes": {}})

    result = run_esctl("task", "cancel", "--actions", "*reindex", "--nodes", "n1")

    assert result.code == 0, result.err
    assert fake_es.last("POST", "/_tasks/_cancel").query == {"actions": ["*reindex"], "nodes": ["n1"]}


@pytest.mark.parametrize(("body", "expected"), [('{"a": 1}', None), ("{oops", "The request body is not valid JSON")])
def test_action_bodies_are_read_as_json(monkeypatch, body, expected):
    from esctl.commands import EsctlAction  # noqa: PLC0415

    class Command(EsctlAction):
        pass

    monkeypatch.setattr("sys.stdin", io.StringIO(body))
    command = Command.__new__(Command)
    parsed_args = argparse.Namespace(body="-")

    if expected is None:
        assert command.read_body(parsed_args) == {"a": 1}
    else:
        with pytest.raises(ValueError, match=expected):
            command.read_body(parsed_args)


def test_optional_action_bodies_default_to_none():
    from esctl.commands import EsctlAction  # noqa: PLC0415

    command = EsctlAction.__new__(EsctlAction)

    assert command.read_body(argparse.Namespace(body=None), required=False) is None
