import argparse
from typing import Any

from elastic_transport import ObjectApiResponse
from typing_extensions import override

from esctl.cmd.settings import AbstractClusterSettings
from esctl.commands import (
    EsctlAction,
    EsctlCommand,
    EsctlLister,
    EsctlShowJson,
    EsctlShowOne,
    ListerResult,
    ShowOneResult,
    add_persistency_arguments,
    selected_persistency,
)
from esctl.formatter import JSONToCliffFormatter
from esctl.utils import flatten_dict


class NodeExclude(AbstractClusterSettings):
    """Show or define the list of nodes excluded from shard allocation."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ShowOneResult:
        setting_name = f"cluster.routing.allocation.exclude.{parsed_args.by}"

        if parsed_args.list is not None:
            self.log.info("Changing node exclusion list (%s) to : %s", setting_name, parsed_args.list)
            self._settings_set(setting_name, parsed_args.list, persistency=selected_persistency(parsed_args))

        # Show both: an exclusion can be set as transient, persistent, or both
        return self._settings_get(setting_name)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_persistency_arguments(super().get_parser(prog_name))

        parser.add_argument(
            "--by",
            help=(
                "Attribute to filter by (default: _ip). "
                "This can be a custom string or one of the built-ins: "
                " _ip, _name, _host."
            ),
            default="_ip",
        )
        parser.add_argument(
            "list",
            metavar="<list>",
            nargs="?",
            help=("Comma-separated list of values nodes should have to be excluded from shard allocation"),
        )

        return parser


class NodeHotThreads(EsctlCommand):
    """Print hot threads on each nodes."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> None:
        self.print_output(self.es.nodes.hot_threads(type=parsed_args.type).body)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "--type",
            help=("The type to sample (default: cpu), valid choices are: 'cpu', 'wait', 'block'"),
            choices=["cpu", "wait", "block"],
            default="cpu",
        )
        return parser


class NodeList(EsctlLister):
    """List nodes."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        nodes = self.rows(self.es.cat.nodes(format="json"))
        for node in nodes:
            # OpenSearch renamed the column
            if "master" not in node and "cluster_manager" in node:
                node["master"] = node.pop("cluster_manager")
        return JSONToCliffFormatter(nodes).format_for_lister(
            columns=[
                ("ip", "IP"),
                ("heap.percent",),
                ("ram.percent",),
                ("cpu"),
                ("load_1m"),
                ("load_5m"),
                ("load_15m"),
                ("node.role", "Role"),
                ("master"),
                ("name"),
            ],
        )


class NodeStats(EsctlShowOne):
    """Returns statistical information about nodes in the cluster."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ShowOneResult:
        stats = self.es.nodes.stats(
            node_id=parsed_args.node,
            metric=parsed_args.metric,
            index_metric=parsed_args.index_metric,
            level=parsed_args.level,
        ).get("nodes")
        self.response = stats

        stats = self.transform(stats)

        # Keys start with a node ID, which must not be split and title-cased like the rest of the key
        return JSONToCliffFormatter(stats, pretty_key=self.pretty_keys, leading_id=True).to_show_one(
            lines=list(stats.keys())
        )

    def transform(self, raw_stats: dict[str, Any]) -> dict[str, Any]:
        if self.uses_table_formatter():
            return flatten_dict(raw_stats)

        return raw_stats

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "--node",
            help="A comma-separated list of node IDs or names to limit the returned information.",
            default=None,
        )
        parser.add_argument(
            "--metric",
            help=(
                "A comma-separated list of metrics you wish returned. Valid choices are: "
                "_all, breaker, fs, http, indices, jvm, os, process, "
                "thread_pool, transport, discovery, indexing_pressure."
            ),
            default=None,
        )
        parser.add_argument(
            "--index-metric",
            help=(
                "A comma-separated list of indices metrics you wish returned. "
                "Isn't used if indices (or all) metric isn't specified."
                "Valid choices are: "
                "_all, completion, docs, fielddata, query_cache, flush, get, indexing, merge, "
                "request_cache, refresh, search, segments, store, warmer, suggest."
            ),
            default=None,
        )
        parser.add_argument(
            "--level",
            help=(
                "Return indices stats aggregated at index, node or shard level. "
                "Valid choices are: indices, node, shards."
            ),
            default="node",
        )

        return parser


def nodes_of(response: ObjectApiResponse[Any]) -> ObjectApiResponse[Any]:
    """The `nodes` part of a response, keyed by node ID, without the `_nodes` and `cluster_name` headers."""
    return ObjectApiResponse(body=response.body.get("nodes", {}), meta=response.meta)


class NodeInfo(EsctlShowJson):
    """Show the configuration of the nodes: roles, settings, JVM, OS, plugins, thread pools..."""

    # Keys start with a node ID
    leading_id = True

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return nodes_of(self.es.nodes.info(node_id=parsed_args.node, metric=parsed_args.metric))

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("--node", help="Comma-separated list of the node IDs or names to show (default: all)")
        parser.add_argument(
            "--metric",
            help=(
                "Comma-separated list of the parts to show: settings, os, process, jvm, thread_pool, transport, http, plugins, "
                "ingest, aggregations, indices (default: all)"
            ),
        )
        return parser


class NodeUsage(EsctlShowJson):
    """Show how many times each REST action ran on each node since it started."""

    # Keys start with a node ID
    leading_id = True

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return nodes_of(self.es.nodes.usage(node_id=parsed_args.node, metric=parsed_args.metric))

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("--node", help="Comma-separated list of the node IDs or names to show (default: all)")
        parser.add_argument(
            "--metric", help="Comma-separated list of the parts to show: rest_actions, aggregations (default: all)"
        )
        return parser


class NodeReloadSecureSettings(EsctlAction):
    """Reload the reloadable secure settings of the nodes from their keystore, like repository credentials."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        password = self.read_from_file_or_stdin("-").rstrip("\n") if parsed_args.password_from_stdin else None
        return self.es.nodes.reload_secure_settings(node_id=parsed_args.node, secure_settings_password=password)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("--node", help="Comma-separated list of the node IDs or names to reload (default: all)")
        parser.add_argument(
            "--password-from-stdin",
            action="store_true",
            help="Read the password of the keystores from stdin, when they are password-protected",
        )
        return parser
