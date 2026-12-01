import argparse
from typing import Any

from elastic_transport import ObjectApiResponse, TextApiResponse
from elasticsearch import BadRequestError
from typing_extensions import override

from esctl.commands import EsctlCat, EsctlLister, ListerResult
from esctl.exceptions import UnsupportedApiError
from esctl.formatter import JSONToCliffFormatter
from esctl.utils import Color

# Disk usage above which `cat allocation` highlights a node. 85% is Elasticsearch's default
# low disk watermark: no new shard is allocated to the node beyond it.
DISK_PERCENT_CRITICAL = 85
DISK_PERCENT_WARNING = 70


class CatAllocation(EsctlLister):
    """Show the number of shards allocated to each node.

    Provides a snapshot of the number of shards allocated to each data node
    and their disk space.
    """

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        allocation = self.transform(self.rows(self.es.cat.allocation(format="json")))

        return JSONToCliffFormatter(allocation).format_for_lister(
            columns=[
                ("shards"),
                ("disk.indices"),
                ("disk.used"),
                ("disk.avail"),
                ("disk.total"),
                ("disk.percent"),
                ("host"),
                ("ip", "IP"),
                ("node"),
            ],
        )

    def transform(self, allocation: list[dict[str, Any]]) -> list[dict[str, Any]]:
        nodes = []

        for node in allocation:
            if self.uses_table_formatter() and node.get("disk.percent") is not None:
                if int(node["disk.percent"]) > DISK_PERCENT_CRITICAL:
                    node["disk.percent"] = Color.colorize(
                        node["disk.percent"],
                        Color.RED,
                    )

                elif int(node["disk.percent"]) > DISK_PERCENT_WARNING:
                    node["disk.percent"] = Color.colorize(
                        node["disk.percent"],
                        Color.YELLOW,
                    )

            nodes.append(node)

        return nodes


class CatPlugins(EsctlLister):
    """Returns information about installed plugins across nodes."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        plugins = self.transform(self.rows(self.es.cat.plugins(format="json")))

        return JSONToCliffFormatter(plugins).format_for_lister(
            columns=[("name", "node"), ("component", "plugin"), ("version")],
        )

    def transform(self, plugins: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return sorted(plugins, key=lambda i: i["name"])


class CatShards(EsctlLister):
    """Provides a detailed view of shard allocation on nodes."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        nodes = [n["name"] for n in self.rows(self.es.cat.nodes(format="json", h="name"))]
        shards = self.transform(
            self.rows(
                self.es.cat.shards(
                    format="json",
                    index=parsed_args.index,
                    h="index,node,shard,prirep",
                )
            ),
            nodes,
        )

        columns = [("index",)] + [
            (
                n,
                n.lower(),
            )
            for n in nodes
        ]

        if self.has_unassigned_shards:
            columns = [*columns, ("UNASSIGNED",)]

        return JSONToCliffFormatter(shards).format_for_lister(columns=columns)

    def transform(self, shards_list: list[dict[str, Any]], nodes: list[str]) -> list[dict[str, Any]]:
        # index name -> node name -> shards: an index can have several shards on the same node
        shards_by_index: dict[str, dict[str, list[str]]] = {}
        self.has_unassigned_shards: bool = False

        for shard in shards_list:
            shard_node = shard.get("node") or "UNASSIGNED"

            if shard_node == "UNASSIGNED":
                self.has_unassigned_shards = True

            shards_by_node = shards_by_index.setdefault(shard["index"], {})
            shards_by_node.setdefault(shard_node, []).append(f"{shard['shard']}{shard['prirep']}")

        return [
            {
                "index": index,
                **dict.fromkeys(nodes, ""),
                **{node: ", ".join(shards) for node, shards in shards_by_node.items()},
            }
            for index, shards_by_node in shards_by_index.items()
        ]

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "index",
            help="A comma-separated list of index names to limit the returned information",
            nargs="?",
        )
        return parser


class CatThreadpool(EsctlLister):
    """Show cluster-wide thread pool statistics per node.

    Thread pools reference : https://www.elastic.co/guide/en/elasticsearch/reference/6.8/modules-threadpool.html  # noqa
    """

    _default_headers = "node_name,name,active,queue,rejected,type"

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        headers = parsed_args.headers or self._default_headers

        thread_pools = self.transform(
            self.rows(
                self.es.cat.thread_pool(
                    format="json",
                    h=headers,
                    thread_pool_patterns=parsed_args.thread_pool_patterns,
                )
            ),
        )

        return JSONToCliffFormatter(thread_pools).format_for_lister(
            columns=[(h,) for h in headers.split(",")],
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)

        parser.add_argument(
            "--thread-pool-patterns",
            help=("A comma-separated list of regular-expressions or strings to filter the thread pools in the output"),
        )
        parser.add_argument(
            "--headers",
            help=("A comma-separated list of column names to display"),
            default=self._default_headers,
            type=str,
        )

        return parser

    def transform(self, raw_thread_pools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not self.uses_table_formatter():
            return raw_thread_pools

        modified_thread_pools = []

        for thread_pool in raw_thread_pools:
            for column, value in thread_pool.items():
                # Colorize any number above 0 in the following columns
                if column in ["active", "queue", "rejected"] and int(value) > 0:
                    thread_pool[column] = Color.colorize(value, Color.RED)

            modified_thread_pools.append(thread_pool)

        return modified_thread_pools


class CatTemplates(EsctlLister):
    """Returns information about existing templates."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        templates = self.rows(self.es.cat.templates(name=parsed_args.name, format="json"))

        return JSONToCliffFormatter(templates).format_for_lister(
            columns=[("name",), ("index_patterns",), ("order",), ("version")],
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "name",
            help="A pattern that returned template names must match",
            nargs="?",
        )
        return parser


class CatHealth(EsctlCat):
    """Show the cluster health in one line."""

    api = "health"


class CatAliases(EsctlCat):
    """List the aliases, with their indices, filters and routing."""

    api = "aliases"
    target = "name"
    target_help = "Comma-separated list or wildcard expression of the aliases to list"


class CatComponentTemplates(EsctlCat):
    """List the component templates. Elasticsearch only."""

    api = "component_templates"
    target = "name"
    target_help = "Wildcard expression of the component templates to list"

    @override
    def call_api(self, **kwargs: object) -> ObjectApiResponse[Any] | TextApiResponse:
        with self.elasticsearch_only("/_cat/component_templates"):
            return super().call_api(**kwargs)


class CatCount(EsctlCat):
    """Show the number of documents of the cluster, or of some indices."""

    api = "count"
    target = "index"
    target_help = (
        "Comma-separated list or wildcard expression of the indices, data streams or aliases to count the documents of"
    )


class CatFielddata(EsctlCat):
    """Show the heap memory used by the fielddata cache of each field, on each node."""

    api = "fielddata"
    target = "fields"
    target_help = "Comma-separated list of the fields to show"


class CatIndices(EsctlCat):
    """List the indices with their health, status, documents count and size, as returned by the `_cat/indices` API."""

    api = "indices"
    target = "index"
    target_help = "Comma-separated list or wildcard expression of the indices to list"


class CatMaster(EsctlCat):
    """Show the elected master node (cluster manager on OpenSearch)."""

    api = "master"


class CatNodeattrs(EsctlCat):
    """List the custom attributes of the nodes."""

    api = "nodeattrs"


class CatNodes(EsctlCat):
    """List the nodes with their roles and resources usage, as returned by the `_cat/nodes` API."""

    api = "nodes"


class CatPendingTasks(EsctlCat):
    """List the cluster-level changes not executed yet, like index creations or shard allocations."""

    api = "pending_tasks"


class CatRecovery(EsctlCat):
    """List the ongoing and completed shard recoveries."""

    api = "recovery"
    target = "index"
    target_help = "Comma-separated list or wildcard expression of the indices to show the recoveries of"


class CatRepositories(EsctlCat):
    """List the snapshot repositories."""

    api = "repositories"


class CatSegments(EsctlCat):
    """List the Lucene segments of the shards."""

    api = "segments"
    target = "index"
    target_help = "Comma-separated list or wildcard expression of the indices to list the segments of"


class CatSnapshots(EsctlCat):
    """List the snapshots of a repository, or of every repository (Elasticsearch only)."""

    api = "snapshots"
    target = "repository"
    target_help = (
        "Comma-separated list or wildcard expression of the repositories to list the snapshots of "
        "(default: all of them, on Elasticsearch only)"
    )

    @override
    def call_api(self, **kwargs: object) -> ObjectApiResponse[Any] | TextApiResponse:
        try:
            return super().call_api(**kwargs)
        except BadRequestError as err:
            if "repository is missing" not in str(err):
                raise
            msg = "OpenSearch lists the snapshots of one repository at a time: pass its name (`esctl repository list` lists them)"
            raise UnsupportedApiError(msg) from err


class CatTasks(EsctlCat):
    """List the tasks running on the nodes."""

    api = "tasks"

    @override
    def call_api(self, **kwargs: object) -> ObjectApiResponse[Any] | TextApiResponse:
        with self.preview_api():
            return super().call_api(**kwargs)
