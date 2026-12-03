import pytest

from tests import command_coverage


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (("cluster", "settings", "get", "x"), "cluster settings get"),
        (("--log-file", "esctl.log", "-v", "config", "show"), "config show"),
        (("task", "show", "-f", "json", "--", "-n1:7"), "task show"),
        (("nope",), None),
    ],
)
def test_command_names_are_found_in_command_lines(argv, expected):
    assert command_coverage.command_name(argv) == expected


def test_local_commands_need_no_coverage():
    commands = command_coverage.cluster_commands()

    assert "cluster health" in commands
    assert "config show" not in commands
