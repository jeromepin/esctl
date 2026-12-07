import argparse
import importlib.metadata
import io
import logging
import os
import subprocess
import sys
import warnings
from unittest import mock

from elastic_transport import SecurityWarning
from urllib3.exceptions import HTTPWarning

from esctl.main import Esctl


def test_log_files_do_not_contain_color_codes(run_esctl, tmp_path):
    log_file = tmp_path / "esctl.log"

    run_esctl("--log-file", str(log_file), "-v", "-v", "-v", "config", "show")

    content = log_file.read_text()
    assert "DEBUG" in content
    assert "\x1b[" not in content


def test_console_levels_are_colored_once_and_names_stay_untouched(run_esctl, fake_es):
    fake_es.on("GET", "/_cluster/health", {"error": "boom"}, status=500)

    for _ in range(3):
        result = run_esctl("cluster", "health")

    assert "[\x1b[95mERROR\x1b[0m]" in result.err
    assert "\x1b[95m\x1b[95m" not in result.err
    assert logging.getLevelName(logging.ERROR) == "ERROR"


def urllib3_warnings_are_silenced() -> bool:

    return any(
        action == "ignore" and module is None and issubclass(HTTPWarning, category)
        for action, _, category, module, _ in warnings.filters
    )


def test_tls_warnings_are_kept_when_certificates_are_verified(run_esctl, fake_es):
    fake_es.on("GET", "/_cluster/health", {"status": "green"})

    result = run_esctl("cluster", "health")

    assert result.code == 0, result.err
    assert not urllib3_warnings_are_silenced()


def test_no_insecure_warning_when_certificate_checks_are_disabled_on_purpose(run_esctl, fake_es, default_config):

    fake_es.on("GET", "/_cluster/health", {"status": "green"})
    default_config["settings"]["no_check_certificate"] = True

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = run_esctl("cluster", "health", config=default_config)

    assert result.code == 0, result.err
    assert not [w for w in caught if issubclass(w.category, SecurityWarning)]


def test_the_terminal_width_is_not_overridden(monkeypatch):

    monkeypatch.delenv("COLUMNS", raising=False)

    Esctl()

    assert "COLUMNS" not in os.environ


def help_text() -> str:
    # Uncolored: Python >= 3.14 colors the help when FORCE_COLOR is set
    with mock.patch.dict(os.environ, {"NO_COLOR": "1"}):
        help_ = Esctl().parser.format_help()
    # Unwrapped: argparse wraps help to the terminal width
    return " ".join(help_.split())


def test_unused_es_version_option_is_gone():
    assert "--es-version" not in help_text()


def test_quiet_mode_only_shows_errors_as_documented(run_esctl, fake_es):
    fake_es.on("GET", "/_cluster/health", {"error": "boom"}, status=500)

    result = run_esctl("-q", "cluster", "health")

    assert "ERROR" in result.err
    assert "WARNING" not in result.err
    assert "-q, --quiet Suppress output except errors." in help_text()


def test_the_app_can_be_subclassed():

    class CustomEsctl(Esctl):
        pass

    assert CustomEsctl().parser.description == importlib.metadata.metadata("esctl")["Summary"]


def test_commands_write_to_the_app_stdout(write_config, fake_es, capsys):

    fake_es.on("GET", "/_cluster/health", {"status": "green"})
    app = Esctl()
    app.stdout = io.StringIO()

    app.run(["--config", str(write_config()), "raw", "/_cluster/health"])

    assert app.stdout.getvalue() == '{"status": "green"}\n'
    assert capsys.readouterr().out == ""


def test_commands_do_not_load_the_interactive_shell(write_config):
    # cmd2 is slow to import and prints a readline warning on import (e.g. on macOS)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from esctl.main import main; code = main(sys.argv[1:]); print('cmd2' in sys.modules)",
            "--config",
            str(write_config()),
            "config",
            "cluster",
            "list",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == "False"
    assert "readline" not in result.stderr.lower()


def test_interactive_shell_runs_multi_word_commands_without_replaying_esctl_options(write_config):
    # cmd2 runs the process arguments as shell commands: `--config <path>` must not be run as commands
    result = subprocess.run(
        [sys.executable, "-m", "esctl.main", "--config", str(write_config()), "-q"],
        input="config cluster list -f value\n",
        capture_output=True,
        text=True,
        check=False,
    )

    # cliff exits with 1 after an interactive session, whatever its commands returned
    assert result.stderr == ""
    assert result.stdout.split() == ["local", "https://localhost:9200"]


def test_interactive_prompt_shows_the_context(write_config, monkeypatch):
    from esctl.interactive import InteractiveApp  # noqa: PLC0415 - loads cmd2, slow to import

    app = Esctl()
    app.run(["--config", str(write_config()), "config", "show"])
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)

    shell = InteractiveApp(app, app.command_manager, io.StringIO(), io.StringIO())

    # NAME comes from the executable name: `esctl` when installed, `pytest` here
    assert shell.prompt == f"({Esctl.NAME} local) "


def option_strings(parser: argparse.ArgumentParser) -> set[str]:
    # argparse has no public API listing the options of a parser
    return {option for action in parser._actions for option in action.option_strings}  # noqa: SLF001


def test_command_options_do_not_collide_with_global_options(write_config):
    # The global parser reads its options anywhere on the command line: a command option with the same name never gets its value
    app = Esctl()
    app.run(["--config", str(write_config()), "config", "show"])
    global_options = option_strings(app.parser)

    collisions = {}
    for entry_point in importlib.metadata.entry_points(group="esctl"):
        command = entry_point.load()(app, None, cmd_name=entry_point.name)
        if clashing := (option_strings(command.get_parser(entry_point.name)) - {"-h", "--help"}) & global_options:
            collisions[entry_point.name] = sorted(clashing)

    assert collisions == {}


def test_interactive_prompt_without_a_context(write_config, default_config, monkeypatch):
    from esctl.interactive import InteractiveApp  # noqa: PLC0415 - loads cmd2, slow to import

    default_config["default-context"] = "deleted"
    app = Esctl()
    app.run(["--config", str(write_config(default_config)), "config", "show"])
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)

    shell = InteractiveApp(app, app.command_manager, io.StringIO(), io.StringIO())

    assert shell.prompt == f"({Esctl.NAME}) "
