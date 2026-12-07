"""Shared fixtures.

`run_esctl` runs the real application end-to-end (argument parsing, config
loading, cliff formatters, and the real elasticsearch-py client). Only the
HTTP node is faked by `fake_es`, so serialization, response wrapping, error
mapping and client-side argument validation all behave like in production.
"""

import copy
import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from elastic_transport import ApiResponseMeta, HttpHeaders, Urllib3HttpNode

from esctl.commands import EsctlCommon
from esctl.config import dump_yaml
from esctl.elasticsearch import Client
from esctl.main import Esctl
from esctl.settings import Settings
from tests import api_contract, command_coverage

DEFAULT_CONFIG: dict[str, Any] = {
    "clusters": {"local": {"servers": ["https://localhost:9200"]}},
    "users": {"admin": {"username": "admin", "password": "secret"}},
    "contexts": {"local": {"cluster": "local", "user": "admin"}},
    "default-context": "local",
    "settings": {"max_retries": 0},
}


class NodeResponse(NamedTuple):
    """What an HTTP node returns to the transport, which only reads `meta` and `body`.

    elastic-transport's own `NodeApiResponse` is private.
    """

    meta: ApiResponseMeta
    body: bytes


@dataclass
class Request:
    method: str
    path: str
    query: dict[str, list[str]]
    headers: dict[str, str]
    raw_body: bytes | None

    @property
    def body(self) -> Any:
        if self.raw_body is None:
            return None
        try:
            return json.loads(self.raw_body)
        except ValueError:
            return self.raw_body.decode()


@dataclass
class Response:
    body: Any
    status: int = 200
    content_type: str = "application/json"
    headers: dict[str, str] = field(default_factory=dict)

    def encode(self) -> bytes:
        if isinstance(self.body, bytes):
            return self.body
        if isinstance(self.body, str) and not self.content_type.endswith("json"):
            return self.body.encode()
        return json.dumps(self.body).encode()


@dataclass
class FakeElasticsearch:
    routes: dict[tuple[str, str], Response] = field(default_factory=dict)
    requests: list[Request] = field(default_factory=list)
    unexpected: list[Request] = field(default_factory=list)
    # Answer like OpenSearch: without the `X-Elastic-Product` header, and refusing Elasticsearch's compatibility media types on
    # requests with a body (observed on OpenSearch 2.19 and 3.10)
    opensearch: bool = False

    def on(
        self, method: str, path: str, body: Any = None, status: int = 200, content_type="application/json", headers=None
    ):
        self.routes[(method.upper(), path)] = Response(copy.deepcopy(body), status, content_type, dict(headers or {}))

    def last(self, method: str, path: str) -> Request:
        matching = [r for r in self.requests if r.method == method.upper() and r.path == path]
        assert matching, f"no {method} {path} request was sent; got {[(r.method, r.path) for r in self.requests]}"
        return matching[-1]

    def handle(self, node_config, method, target, body=None, headers=None, **_kwargs):
        url = urlsplit(target)
        request = Request(
            method=method,
            # Decoded: routes are declared as written, like `/_tasks/node:1`
            path=unquote(url.path),
            query=parse_qs(url.query),
            headers={k.lower(): v for k, v in (headers or {}).items()},
            raw_body=body,
        )
        self.requests.append(request)

        content_type = request.headers.get("content-type", "")
        response = self.routes.get((method, request.path))
        if self.opensearch and body is not None and content_type.startswith("application/vnd.elasticsearch+json"):
            response = Response(
                {"error": f"Content-Type header [{content_type}] is not supported", "status": 406}, status=406
            )
        elif response is None:
            self.unexpected.append(request)
            response = Response({"error": f"no fake route for {method} {url.path}"}, status=404)

        headers = {"content-type": response.content_type, **response.headers}
        if not self.opensearch:
            headers["x-elastic-product"] = "Elasticsearch"

        meta = ApiResponseMeta(
            status=response.status,
            http_version="1.1",
            headers=HttpHeaders(headers),
            duration=0.0,
            node=node_config,
        )
        return NodeResponse(meta, response.encode())


@pytest.fixture
def fake_es(monkeypatch, request):
    """The HTTP node of the client, answering the routes declared with `on()`.

    Every request must follow the API specifications of Elasticsearch and OpenSearch (tests/api_contract.py), unless the test is
    marked `no_api_contract` (like the tests of `raw`, which sends any request).
    """
    fake = FakeElasticsearch()

    def perform_request(node_self, method, target, body=None, headers=None, **kwargs):
        return fake.handle(node_self.config, method, target, body=body, headers=headers, **kwargs)

    monkeypatch.setattr(Urllib3HttpNode, "perform_request", perform_request)
    yield fake

    unexpected = [(r.method, r.path) for r in fake.unexpected]
    assert not unexpected, f"requests without a fake route: {unexpected}"

    if request.node.get_closest_marker("no_api_contract") is None:
        problems = [
            problem
            for r in fake.requests
            for problem in api_contract.violations(r.method, r.path, set(r.query), r.body)
        ]
        assert not problems, "requests not following the API specifications:\n" + "\n".join(dict.fromkeys(problems))


@pytest.fixture
def write_config(tmp_path: Path):
    def write(config: dict[str, Any] | None = None, name: str = "esctlrc.yml") -> Path:
        path = tmp_path / name
        path.write_text(dump_yaml(DEFAULT_CONFIG if config is None else config))
        return path

    return write


@pytest.fixture
def body_file(tmp_path: Path):
    """Write a JSON request body to a file, and return its path for `--body`."""

    def write(body: Any, name: str = "body.json") -> str:
        path = tmp_path / name
        path.write_text(json.dumps(body))
        return str(path)

    return write


@pytest.fixture
def default_config() -> dict[str, Any]:
    return copy.deepcopy(DEFAULT_CONFIG)


@dataclass
class Result:
    code: int
    out: str
    err: str

    def json(self) -> Any:
        return json.loads(self.out)


@pytest.fixture
def run_esctl(write_config, fake_es, capsys):  # noqa: ARG001 - fake_es is only needed to patch the HTTP layer
    """Run `esctl <argv>` and return its exit code and captured output."""

    def run(*argv: str, config: dict[str, Any] | Path | None = None, app_class=Esctl) -> Result:
        config_path = config if isinstance(config, Path) else write_config(config)
        try:
            code = app_class().run(["--config", str(config_path), *argv])
        except SystemExit as exit_:
            code = exit_.code if isinstance(exit_.code, int) else 1
        out, err = capsys.readouterr()
        command_coverage.record("fake", argv, code, err)
        return Result(code, out, err)

    return run


def pytest_sessionfinish(session: pytest.Session) -> None:
    """Fail the session when a command never ran (see tests/command_coverage.py)."""
    if os.environ.get(command_coverage.VARIABLE, "") == "" or session.exitstatus != pytest.ExitCode.OK:
        return
    missing = command_coverage.missing()
    if missing:
        reporter = session.config.pluginmanager.getplugin("terminalreporter")
        assert reporter is not None
        for kind, commands in missing.items():
            where = "against the fake server" if kind == "fake" else "against the server"
            reporter.write_line(f"Commands never run {where}: {', '.join(commands)}", red=True)
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.fixture(autouse=True)
def _isolate_global_state():
    """Esctl configures the root logger and the client on every run: undo it."""
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    for handler in root.handlers:
        if handler not in handlers:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level)
    Client.reset()

    # A test that starts a patch without stopping it leaks into every later test.
    for owner in (EsctlCommon, Settings):
        assert isinstance(owner.__dict__["es"], property), f"{owner.__name__}.es was left patched"
