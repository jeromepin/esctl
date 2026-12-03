"""Commands the test servers can't always run successfully: no dangling index, no cross-cluster replication, security disabled.

The tests check that each request reaches its API, which answers with the expected error, or that esctl explains why the server
doesn't have the API.
"""

import pytest

UNKNOWN_UUID = "zzzzzzzzzzzzzzzzzzzzzz"  # spellchecker:disable-line


def test_task_cancel_without_matching_task(run_esctl):
    result = run_esctl("task", "cancel", "--actions", "esctl:no-such-action*")

    assert result.code == 0, result.err
    assert result.json() == {"nodes": {}}


@pytest.mark.parametrize("action", ["import", "delete"])
def test_dangling_commands_reach_their_api(run_esctl, action):
    run_esctl(
        "dangling",
        action,
        "--accept-data-loss",
        UNKNOWN_UUID,
        expected_error=f"No dangling index found for UUID [{UNKNOWN_UUID}]",
    )


def test_data_stream_promote_reaches_its_api(run_esctl, distribution, unique):
    if distribution == "opensearch":
        run_esctl("data-stream", "promote", unique, expected_error="This command needs Elasticsearch")
    else:
        # Promoting needs a data stream replicated by cross-cluster replication
        run_esctl("data-stream", "promote", unique, expected_error=f"data stream [{unique}] does not exist")


@pytest.mark.parametrize(
    ("argv", "column", "expected"),
    [(("users", "get"), "Username", "elastic"), (("roles", "get"), "Role", "superuser")],
    ids=["users get", "roles get"],
)
def test_security_commands(run_esctl, distribution, secured, argv, column, expected):
    result = run_esctl(*argv, "-f", "json")

    if distribution == "opensearch":
        # Its security plugin has other APIs
        assert result.code == 1
        assert "This command needs Elasticsearch" in result.err
    elif secured:
        assert result.code == 0, result.err
        assert expected in [row[column] for row in result.json()]
    else:
        assert result.code == 1
        assert "This command needs the Elasticsearch security features, disabled on this cluster" in result.err
