"""Check that the tests run every command talking to a cluster, against the fake server and against a real one.

Both `run_esctl` fixtures record the commands they run (`record()`). A command is covered when one of its runs succeeds, or stops
to explain that the server doesn't have its API (Elasticsearch-only commands on OpenSearch).

At the end of the session, `missing()` lists the commands that never ran: the unit tests against the fake (`fake`), the
integration tests against a real server (`server`). It only makes sense on whole test suites: the check is enabled by
ESCTL_TEST_COMMAND_COVERAGE (set by CI and the Makefile), so that running some tests only doesn't fail.
"""

import importlib.metadata
from collections.abc import Sequence
from functools import cache
from typing import Literal

VARIABLE = "ESCTL_TEST_COMMAND_COVERAGE"

Kind = Literal["fake", "server"]

# Whether a kind of tests ran, and the commands they covered
_ran: dict[str, set[str]] = {}


@cache
def command_names() -> frozenset[str]:
    return frozenset(entry_point.name for entry_point in importlib.metadata.entry_points(group="esctl"))


@cache
def cluster_commands() -> frozenset[str]:
    """The commands talking to a cluster: local ones (`config ...`) neither need a server nor send requests."""
    return frozenset(
        entry_point.name
        for entry_point in importlib.metadata.entry_points(group="esctl")
        if getattr(entry_point.load(), "requires_cluster", False)
    )


def command_name(argv: Sequence[str]) -> str | None:
    """The command of an esctl command line: the longest sequence of arguments naming a command (`cluster settings get`)."""
    names = command_names()
    found = [
        " ".join(argv[i:j])
        for i in range(len(argv))
        for j in range(i + 1, len(argv) + 1)
        if " ".join(argv[i:j]) in names
    ]
    return max(found, key=len, default=None)


def record(kind: Kind, argv: Sequence[str], code: int, err: str) -> None:
    covered = _ran.setdefault(kind, set())
    name = command_name(argv)
    if name is not None and (code == 0 or "This command needs" in err):
        covered.add(name)


def missing() -> dict[str, list[str]]:
    """The commands never covered, by kind of tests that ran."""
    return {
        kind: sorted(cluster_commands() - covered) for kind, covered in _ran.items() if cluster_commands() - covered
    }
