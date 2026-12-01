"""Run esctl against a real Elasticsearch, at ESCTL_TEST_ELASTICSEARCH_URL.

The tests are skipped when the variable is not set. `make test-integration` starts Elasticsearch in Docker and sets it.
"""

import os
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from esctl.main import Esctl
from tests.conftest import Result

ELASTICSEARCH_URL_VARIABLE = "ESCTL_TEST_ELASTICSEARCH_URL"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if item.path.is_relative_to(Path(__file__).parent):
            item.add_marker(pytest.mark.integration)


@pytest.fixture
def elasticsearch_url() -> str:
    url = os.environ.get(ELASTICSEARCH_URL_VARIABLE, "")
    if not url:
        pytest.skip(f"{ELASTICSEARCH_URL_VARIABLE} is not set")
    return url


@pytest.fixture
def run_esctl(elasticsearch_url, tmp_path, capsys):
    """Run `esctl <argv>` against the real Elasticsearch: overrides the root fixture, which fakes it."""
    config: dict[str, Any] = {
        "clusters": {"test": {"servers": [elasticsearch_url]}},
        "contexts": {"test": {"cluster": "test"}},
        "default-context": "test",
        "settings": {"max_retries": 0, "timeout": 30},
    }
    config_path = tmp_path / "esctlrc.yml"
    config_path.write_text(yaml.safe_dump(config))

    def run(*argv: str) -> Result:
        try:
            code = Esctl().run(["--config", str(config_path), *argv])
        except SystemExit as exit_:
            code = exit_.code if isinstance(exit_.code, int) else 1
        out, err = capsys.readouterr()
        return Result(code, out, err)

    return run


@pytest.fixture
def index_name(request, run_esctl):
    """An index name unique to the test. The index and its `-copy` are deleted after the test."""
    name = re.sub(r"[^a-z0-9]+", "-", f"esctl-{request.node.name}".lower()).strip("-")
    yield name
    # Elasticsearch refuses to delete indices by wildcard
    run_esctl("raw", "-X", "DELETE", f"/{name},{name}-copy?ignore_unavailable=true")
