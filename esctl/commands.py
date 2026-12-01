import argparse
import logging
import sys
from collections.abc import Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import jmespath
from cliff.app import App
from cliff.command import Command
from cliff.formatters.table import TableFormatter
from cliff.lister import Lister
from cliff.show import ShowOne
from elastic_transport import ObjectApiResponse, TextApiResponse
from elasticsearch import BadRequestError, Elasticsearch
from typing_extensions import override

from esctl.elasticsearch import Client
from esctl.exceptions import UnsupportedApiError
from esctl.settings import ClusterSettings, IndexSettings, Persistency
from esctl.utils import Color

# What cliff's Lister.take_action() returns: column names, then one sequence of values per row
ListerResult = tuple[tuple[str, ...], Iterable[Sequence[Any]]]
# What cliff's ShowOne.take_action() returns: field names, then their values
ShowOneResult = tuple[tuple[str, ...], tuple[Any, ...]]

if TYPE_CHECKING:
    # Not imported at runtime: when run with `python -m esctl.main`, it would
    # load a second, never initialized copy of the module
    from esctl.main import Esctl


class EsctlCommon:
    log = logging.getLogger(__name__)
    # Set by cliff on display commands (listers and show-ones) when they run
    formatter: object = None
    # Set by cliff's Command constructor
    app: App

    @property
    def esctl(self) -> "Esctl":
        """The running app, which cliff types as its base App."""
        # Not checked with isinstance(): when run with `python -m esctl.main`, the app is an instance of
        # `__main__.Esctl`, which is not `esctl.main.Esctl`
        return cast("Esctl", self.app)

    # Whether the command talks to Elasticsearch. Local commands neither
    # resolve credentials nor run the context's pre-commands.
    requires_cluster = True
    cluster_settings = ClusterSettings()
    index_settings = IndexSettings()

    @property
    def es(self) -> Elasticsearch:
        return Client.get()

    def _sort_and_order_dict(self, dct: Mapping[str, Any]) -> dict[str, Any]:
        return {e[0]: e[1] for e in sorted(dct.items())}

    def print_success(self, message: object) -> None:
        self.print_output(f"{Color.colorize('==>', Color.GREEN)} {message}")

    def print_output(self, message: object) -> None:
        # Write where cliff expects commands to write, instead of sys.stdout
        self.app.stdout.write(f"{message}\n")

    def uses_table_formatter(self) -> bool:
        return isinstance(self.formatter, TableFormatter)

    @staticmethod
    def rows(response: ObjectApiResponse[Any] | TextApiResponse) -> list[dict[str, Any]]:
        """Rows of a `cat` API response requested with `format="json"`."""
        body = response.body
        if not isinstance(body, list):
            msg = f"Expected a list of rows, got {type(body).__name__}"
            raise TypeError(msg)
        return body

    def read_from_file_or_stdin(self, path: str | None) -> str:
        """Read some content from a file, or from stdin when the path is undefined or `-`."""
        if path is not None and path != "-":
            return Path(path).expanduser().read_text()
        # typeshed types sys.stdin as possibly missing (`TextIO | Any`)
        return str(sys.stdin.read())

    @contextmanager
    def elasticsearch_only(self, api: str) -> Generator[None]:
        """Explain the error of an API that OpenSearch doesn't have, instead of its `no handler found for uri`."""
        try:
            yield
        except BadRequestError as err:
            if "no handler found for uri" not in str(err):
                raise
            msg = f"This command needs Elasticsearch: the server has no {api} API (OpenSearch doesn't have it)"
            raise UnsupportedApiError(msg) from err

    def request(
        self,
        verb: str,
        route: str,
        body: dict[str, Any] | str | None,
    ) -> object:
        """Send an arbitrary request and return the decoded response body."""
        headers = {"accept": "application/json"}
        if body is not None:
            headers["content-type"] = "application/json"

        if not route.startswith("/"):
            route = f"/{route}"

        return self.es.perform_request(verb.upper(), route, headers=headers, body=body).body

    def objects_list_to_flat_dict(self, lst: list[dict[str, Any]]) -> dict[str, Any]:
        """Convert a list of dict to a flattened dict with full name.

        :Example:
                node.jvm.versions = [{"version":"12.0.1","vm_name":"OpenJDK 64-Bit Server VM","vm_version":"12.0.1+12",
                "vm_vendor":"Oracle Corporation","bundled_jdk":true,"using_bundled_jdk":true,"count":1}] # noqa: E501
            becomes
                {
                    "node.jvm.versions[0].version": "12.0.1",
                    "node.jvm.versions[0].vm_name": "OpenJDK 64-Bit Server VM"
                }

        :param lst: A list of dict to flatten
        :paramtype lst: list
        :return: A dict
        :rtype: dict
        """
        flat_dict = {}
        for index, element in enumerate(lst):
            for attribute, value in element.items():
                flat_dict[f"[{index}].{attribute}"] = value

        return flat_dict

    def _delete_and_merge_inner_dict_into_parent(
        self,
        parent_dict: dict[str, Any],
        key: str,
    ) -> dict[str, Any]:
        """Merge a inner dictionary into it's parent.

        :Example:
                {
                    "name" : "es-node-01",
                    "cluster_name" : "my-cluster",
                    "cluster_uuid" : "aBcDeFgHiJkLmNoPqRsTuV",
                    "version" : {
                        "number" : "7.0.1",
                        "build_flavor" : "default",
                        "build_type" : "deb",
                        "build_hash" : "e4efcb5",
                        "build_date" : "2019-04-29T12:56:03.145736Z",
                        "build_snapshot" : false,
                        "lucene_version" : "8.0.0",
                        "minimum_wire_compatibility_version" : "6.7.0",
                        "minimum_index_compatibility_version" : "6.0.0-beta1"
                    },
                    "tagline" : "You Know, for Search"
                }
            becomes
                {
                    "name" : "es-node-01",
                    "cluster_name" : "my-cluster",
                    "cluster_uuid" : "aBcDeFgHiJkLmNoPqRsTuV",
                    "version.number" : "7.0.1",
                    "version.build_flavor" : "default",
                    "version.build_type" : "deb",
                    "version.build_hash" : "e4efcb5",
                    "version.build_date" : "2019-04-29T12:56:03.145736Z",
                    "version.build_snapshot" : false,
                    "version.lucene_version" : "8.0.0",
                    "version.minimum_wire_compatibility_version" : "6.7.0",
                    "version.minimum_index_compatibility_version" : "6.0.0-beta1",
                    "tagline" : "You Know, for Search"
                }

        :param parent_dict: The parent dict containing an inner dict
        :paramtype parent_dict: dict
        :param key: The key where the inner dict stands
        :paramtype key: str
        :return: The parent dict with the merged inner dict
        :rtype: dict
        """
        for k, v in parent_dict[key].items():
            parent_dict[f"{key}.{k}"] = v
        del parent_dict[key]

        return parent_dict


class EsctlCommand(Command, EsctlCommon):
    """Simple command to run. Doesn't expect any output."""


def add_persistency_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Add the mutually exclusive `--transient` (default) and `--persistent` flags."""
    persistency_group = parser.add_mutually_exclusive_group()
    persistency_group.add_argument(
        "--transient",
        action="store_true",
        help=("Set setting as transient (default)"),
    )
    persistency_group.add_argument(
        "--persistent",
        action="store_true",
        help=("Set setting as persistent"),
    )
    return parser


def selected_persistency(parsed_args: argparse.Namespace) -> Persistency:
    """The persistency selected with `add_persistency_arguments()` flags."""
    return "persistent" if parsed_args.persistent else "transient"


class EsctlCommandWithPersistency(EsctlCommand):
    """Add mutually exclusive arguments `transient` and `persistent` to
    be used when working with settings, logging, etc...
    """

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        return add_persistency_arguments(super().get_parser(prog_name))


class EsctlCommandIndex(EsctlCommand):
    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "index",
            help=("Comma-separated list or wildcard expression of index names used to limit the request."),
        )
        return parser


class EsctlCommandLogging(EsctlCommandWithPersistency):
    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("logger", metavar="<logger>", help=("Logger"))
        return parser


class EsctlLister(Lister, EsctlCommon):
    """Expect a list of elements in order to create a multi-columns table."""


class EsctlListerIndexSetting(EsctlLister):
    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("index", metavar="<index>", help=("Index"))
        parser.add_argument(
            "setting",
            metavar="<setting>",
            help=("Setting"),
            nargs="?",
            default="*",
        )
        return parser


class EsctlShowOne(ShowOne, EsctlCommon):
    """Expect a key-value list to create a two-columns table.

    Commands store the API response they display in `self.response`, so
    `--jmespath` can query it; and pass `self.pretty_keys` to the formatter
    when they prettify keys, so `--no-pretty` can disable it.
    """

    response: Any = None
    pretty_keys: bool = True

    @override
    def run(self, parsed_args: argparse.Namespace) -> int:
        self.pretty_keys = not parsed_args.no_pretty
        return super().run(parsed_args)

    @override
    def produce_output(
        self, parsed_args: argparse.Namespace, column_names: Sequence[str], data: Sequence[object]
    ) -> int:
        if parsed_args.jmespath is not None:
            source = self.response if self.response is not None else dict(zip(column_names, data, strict=True))
            column_names, data = ("Result",), (self.jmespath_search(parsed_args.jmespath, source),)

        return super().produce_output(parsed_args, column_names, data)

    def jmespath_search(self, expression: str, data: object, options: jmespath.Options | None = None) -> object:
        return jmespath.search(expression, data, options=options)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "--no-pretty",
            action="store_true",
            help=("Don't format keys. (Like `ingest.total.count` into `Ingest Total Count`)"),
        )
        parser.add_argument(
            "--jmespath",
            help=(
                "[Experimental] Execute a JMESPath query on the API response instead of displaying it. "
                "See https://jmespath.org for help."
            ),
        )
        return parser
