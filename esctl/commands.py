import argparse
import json
import logging
import sys
import warnings
from collections.abc import Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, cast

import jmespath
from cliff.app import App
from cliff.command import Command
from cliff.formatters.json_format import JSONFormatter
from cliff.formatters.table import TableFormatter
from cliff.formatters.yaml_format import YAMLFormatter
from cliff.lister import Lister
from cliff.show import ShowOne
from elastic_transport import ObjectApiResponse, TextApiResponse
from elasticsearch import ApiError, Elasticsearch
from elasticsearch.exceptions import GeneralAvailabilityWarning
from typing_extensions import override

from esctl.elasticsearch import Client
from esctl.exceptions import UnsupportedApiError
from esctl.formatter import JSONToCliffFormatter, TableKey
from esctl.settings import ClusterSettings, IndexSettings, Persistency
from esctl.utils import Color, flatten_dict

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

    def print_json(self, response: object) -> None:
        """Print an API response, or any JSON value, as indented JSON."""
        self.print_output(json.dumps(getattr(response, "body", response), indent=2))

    def print_output(self, message: object) -> None:
        # Write where cliff expects commands to write, instead of sys.stdout
        self.app.stdout.write(f"{message}\n")

    def uses_table_formatter(self) -> bool:
        return isinstance(self.formatter, TableFormatter)

    def uses_nested_formatter(self) -> bool:
        """Whether the output format shows nested values (JSON, YAML), instead of one value per field."""
        return isinstance(self.formatter, JSONFormatter | YAMLFormatter)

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

    def read_body(self, parsed_args: argparse.Namespace, *, required: bool = True) -> Any:  # noqa: ANN401 - any JSON value
        """The JSON request body given with `--body` (see `add_body_argument()`), or None when it is optional and not given."""
        if parsed_args.body is None and not required:
            return None
        raw = self.read_from_file_or_stdin(parsed_args.body)
        try:
            return json.loads(raw)
        except json.JSONDecodeError as err:
            msg = f"The request body is not valid JSON: {err}"
            raise ValueError(msg) from err

    @staticmethod
    @contextmanager
    def preview_api() -> Generator[None]:
        """Call an API the client warns about on every call (technical preview, experimental): not actionable for esctl users."""
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", GeneralAvailabilityWarning)
            yield

    @contextmanager
    def elasticsearch_only(
        self, api: str, requirement: str = "Elasticsearch", elasticsearch_requirement: str | None = None
    ) -> Generator[None]:
        """Explain the error of an API the server doesn't have, instead of `no handler found for uri` (400), or
        `Incorrect HTTP method for uri` (405) when the path matches another route (`/_data_stream/_modify`, `/_data_stream/{name}`).

        OpenSearch lacks some Elasticsearch APIs: the error says the command needs `requirement`. Elasticsearch lacks the APIs of
        its disabled features (like security): the error says the command needs `elasticsearch_requirement`. Elasticsearch puts
        its product header on its errors too.
        """
        try:
            yield
        except ApiError as err:
            status, message = err.meta.status, str(err)
            if not (
                (status == HTTPStatus.BAD_REQUEST and "no handler found for uri" in message)
                or (status == HTTPStatus.METHOD_NOT_ALLOWED and "Incorrect HTTP method for uri" in message)
            ):
                raise
            if err.meta.headers.get("x-elastic-product") == "Elasticsearch":
                needed = elasticsearch_requirement or "a feature disabled on this Elasticsearch, or a newer version"
                msg = f"This command needs {needed}: the server has no {api} API"
            else:
                detail = " (OpenSearch doesn't have it)" if requirement == "Elasticsearch" else ""
                msg = f"This command needs {requirement}: the server has no {api} API{detail}"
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


def add_body_argument(parser: argparse.ArgumentParser, *, required: bool) -> argparse.ArgumentParser:
    """Add `--body PATH`: the JSON request body, read from a file or from stdin (`-`)."""
    default = "`-` or none for stdin" if required else "`-` for stdin (default: no body)"
    parser.add_argument("--body", metavar="PATH", help=f"Path to the JSON request body, {default}")
    return parser


class EsctlCat(EsctlLister):
    """A `_cat` API, displaying the columns it returns.

    Subclasses set `api`, the method of `es.cat` to call, and optionally `target`, an optional positional argument passed to the API
    under the same name (like `index`), described by `target_help`.
    """

    api: ClassVar[str]
    target: ClassVar[str | None] = None
    target_help: ClassVar[str] = ""

    def call_api(self, **kwargs: object) -> ObjectApiResponse[Any] | TextApiResponse:
        return getattr(self.es.cat, self.api)(**kwargs)

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        kwargs: dict[str, Any] = {"format": "json"}
        if parsed_args.headers:
            kwargs["h"] = parsed_args.headers
        if parsed_args.sort:
            kwargs["s"] = parsed_args.sort
        if self.target is not None and getattr(parsed_args, self.target) is not None:
            kwargs[self.target] = getattr(parsed_args, self.target)

        rows = self.rows(self.call_api(**kwargs))
        # Every column of every row, in the order Elasticsearch returns them
        columns = list(dict.fromkeys(column for row in rows for column in row))

        return JSONToCliffFormatter(rows).format_for_lister(columns=columns)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        if self.target is not None:
            parser.add_argument(self.target, nargs="?", default=None, help=self.target_help)
        parser.add_argument(
            "--headers",
            metavar="COLUMNS",
            help="Comma-separated list of the columns to display, from the API's `h` parameter (`*` for all of them)",
        )
        parser.add_argument(
            "--sort",
            metavar="COLUMNS",
            help="Comma-separated list of the columns to sort by (`column:desc` to reverse)",
        )
        return parser


class EsctlShowJson(EsctlShowOne):
    """Display a JSON API response: as is in JSON or YAML, flattened into `key.sub_key` lines in the other formats.

    Subclasses implement `fetch()`. They set `leading_id` when the top-level keys are identifiers (node IDs, index or template
    names...): those are kept as-is in the field names, even when they contain dots (`.ds-logs-000001`).
    """

    leading_id: ClassVar[bool] = False

    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        raise NotImplementedError

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ShowOneResult:
        self.response = self.fetch(parsed_args).body
        if self.leading_id:
            return self._by_identifier(self.response)

        data = self.response if self.uses_nested_formatter() else flatten_dict(self.response)
        return JSONToCliffFormatter(data, pretty_key=self.pretty_keys).to_show_one(lines=list(data))

    def _by_identifier(self, response: Mapping[str, Any]) -> ShowOneResult:
        data: dict[str, Any] = {}
        lines: list[tuple[str, str]] = []
        for identifier, value in response.items():
            # One field per identifier in JSON or YAML, one per flattened field of its value otherwise
            fields = (
                flatten_dict(value)
                if isinstance(value, dict) and value and not self.uses_nested_formatter()
                else {"": value}
            )
            for key, field_value in fields.items():
                full_key = f"{identifier}.{key}" if key else identifier
                # The key is given with its name: the formatter would split the identifier at its dots
                name = f"{identifier} {TableKey(key).name}" if key and self.pretty_keys else full_key
                data[full_key] = field_value
                lines.append((full_key, name))

        return JSONToCliffFormatter(data).to_show_one(lines=lines)


class EsctlAction(EsctlCommand):
    """Call an API changing the cluster, and print its JSON response.

    Subclasses implement `perform()`, reading the request body given with `--body` with `read_body()`.
    """

    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        raise NotImplementedError

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> None:
        self.print_json(self.perform(parsed_args))
