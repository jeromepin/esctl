"""Run esctl against a real Elasticsearch or OpenSearch, at ESCTL_TEST_URL.

The tests are skipped when the variable is not set. When the server runs with its security features (TLS and authentication),
ESCTL_TEST_USER and ESCTL_TEST_PASSWORD are its credentials. `make test-integration` starts Elasticsearch then OpenSearch in Docker,
each without then with security, and sets them.
"""

import os
import re
import uuid
from pathlib import Path
from typing import Any

import pytest

from esctl.config import dump_yaml
from esctl.main import Esctl
from tests import command_coverage
from tests.conftest import Result

URL_VARIABLE = "ESCTL_TEST_URL"
USER_VARIABLE = "ESCTL_TEST_USER"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if item.path.is_relative_to(Path(__file__).parent):
            item.add_marker(pytest.mark.integration)


@pytest.fixture
def server_url() -> str:
    url = os.environ.get(URL_VARIABLE, "")
    if not url:
        pytest.skip(f"{URL_VARIABLE} is not set")
    return url


@pytest.fixture
def secured() -> bool:
    """Whether the server runs with its security features: TLS with a self-signed certificate, and authentication."""
    return bool(os.environ.get(USER_VARIABLE))


@pytest.fixture
def run_esctl(server_url, secured, tmp_path, capsys):
    """Run `esctl <argv>` against the real server: overrides the root fixture, which fakes it."""
    config: dict[str, Any] = {
        "clusters": {"test": {"servers": [server_url]}},
        "contexts": {"test": {"cluster": "test"}},
        "default-context": "test",
        "settings": {"max_retries": 0, "timeout": 30},
    }
    if secured:
        config["users"] = {
            "test": {"username": os.environ[USER_VARIABLE], "password": os.environ["ESCTL_TEST_PASSWORD"]}
        }
        config["contexts"]["test"]["user"] = "test"
        # The test servers generate their certificates
        config["settings"]["no_check_certificate"] = True
    config_path = tmp_path / "esctlrc.yml"
    config_path.write_text(dump_yaml(config))

    def run(*argv: str, expected_error: str | None = None) -> Result:
        """`expected_error`: the command must fail with this error of the server. For commands the test servers can't run
        successfully (no dangling index, no cross-cluster replication): it still checks that the request reaches the API.
        """
        try:
            code = Esctl().run(["--config", str(config_path), *argv])
        except SystemExit as exit_:
            code = exit_.code if isinstance(exit_.code, int) else 1
        out, err = capsys.readouterr()
        if expected_error is not None:
            assert code == 1, f"expected {expected_error!r}, got exit code {code}: {err}"
            assert expected_error in err, err
            # The API answered: the command is covered
            code = 0
        command_coverage.record("server", argv, code, err)
        return Result(code, out, err)

    return run


@pytest.fixture
def index_name(request, run_esctl):
    """An index name unique to the test. The index and its `-copy` are deleted after the test."""
    name = re.sub(r"[^a-z0-9]+", "-", f"esctl-{request.node.name}".lower()).strip("-")
    yield name
    # Elasticsearch refuses to delete indices by wildcard
    run_esctl("raw", "-X", "DELETE", f"/{name},{name}-copy?ignore_unavailable=true")


@pytest.fixture
def unique() -> str:
    """A prefix unique to the test, for the names of what it creates: the servers keep what a failed test didn't delete."""
    return f"esctl-{uuid.uuid4().hex[:8]}"


@pytest.fixture
def server_version(run_esctl) -> tuple[int, ...]:
    """The version of the server, like (3, 10, 1)."""
    number = run_esctl("raw", "/").json()["version"]["number"]
    assert isinstance(number, str), number
    return tuple(int(part) for part in number.split("-")[0].split("."))


@pytest.fixture
def distribution(run_esctl) -> str:
    """`elasticsearch` or `opensearch`."""
    distribution = run_esctl("raw", "/").json()["version"].get("distribution", "elasticsearch")
    assert isinstance(distribution, str), distribution
    assert distribution in {"elasticsearch", "opensearch"}, distribution
    return distribution
