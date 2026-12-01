import argparse
from typing import Any

import elasticsearch
from elastic_transport import ObjectApiResponse
from typing_extensions import override

from esctl.cmd.settings import AbstractClusterSettings
from esctl.commands import (
    EsctlAction,
    EsctlLister,
    EsctlShowJson,
    EsctlShowOne,
    ListerResult,
    ShowOneResult,
    add_body_argument,
    add_persistency_arguments,
    selected_persistency,
)
from esctl.formatter import JSONToCliffFormatter
from esctl.utils import Color, flatten_dict


class ClusterAllocationExplain(EsctlShowOne):
    """Provide explanations for shard allocations failures."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ShowOneResult:
        try:
            response = self.es.cluster.allocation_explain()
            self.response = response.body
        except elasticsearch.BadRequestError:
            # Without a body, Elasticsearch explains the first unassigned shard
            # and answers 400 when there is none
            self.log.warning(
                "Unable to find any unassigned shards to explain. This may indicate that all shards are allocated.",
            )

            return ((), ())

        unassigned_info = response.get("unassigned_info") or {}
        output = {
            "index": response.get("index"),
            "can_allocate": response.get("can_allocate"),
            "explanation": response.get("allocate_explanation"),
            "last_allocation_status": unassigned_info.get("last_allocation_status"),
            "reason": unassigned_info.get("reason"),
        }

        for node in response.get("node_allocation_decisions") or []:
            # Nodes where the shard could be allocated have no deciders
            deciders = node.get("deciders") or [{}]
            output[node.get("node_name")] = deciders[0].get("explanation", node.get("node_decision"))

        return (tuple(output.keys()), tuple(output.values()))


class ClusterHealth(EsctlShowOne):
    """Show the cluster health."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ShowOneResult:
        self.response = self.es.cluster.health().body
        health = self._sort_and_order_dict(self.response)

        if self.uses_table_formatter():
            health["status"] = Color.colorize(
                health["status"],
                getattr(Color, health["status"].upper()),
            )

        return (tuple(health.keys()), tuple(health.values()))


class ClusterInfo(EsctlShowOne):
    """Show basic information about the cluster."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ShowOneResult:
        self.response = self.es.info().body
        # Flattening edits the top-level keys: keep the response intact for --jmespath
        infos = dict(self.response)

        if self.uses_table_formatter():
            infos = self._delete_and_merge_inner_dict_into_parent(infos, "version")

        return (tuple(infos.keys()), tuple(infos.values()))


class ClusterStats(EsctlShowOne):
    """Show cluster stats."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ShowOneResult:
        self.response = self.es.cluster.stats().body
        cluster_stats = self._sort_and_order_dict(
            self.transform(flatten_dict(self.response)),
        )

        return (tuple(cluster_stats.keys()), tuple(cluster_stats.values()))

    def transform(self, stats: dict[str, Any]) -> dict[str, Any]:
        for attribute in [
            "nodes.jvm.versions",
            "nodes.os.cpu",
            "nodes.plugins",
            "nodes.os.names",
            "nodes.os.pretty_names",
            "nodes.packaging_types",
        ]:
            if attribute in stats:
                for key, value in self.objects_list_to_flat_dict(stats[attribute]).items():
                    stats.update({f"{attribute}{key}": value})

                del stats[attribute]

        return stats


class ClusterRoutingAllocationEnable(AbstractClusterSettings):
    """Get and set the cluster's routing allocation policy."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ShowOneResult:
        if parsed_args.status is not None:
            self._settings_set(
                "cluster.routing.allocation.enable",
                parsed_args.status,
                persistency=selected_persistency(parsed_args),
            )

        return self._settings_get("cluster.routing.allocation.enable")

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_persistency_arguments(super().get_parser(prog_name))

        parser.add_argument(
            "status",
            nargs="?",
            help=("Routing allocation status"),
            choices=["all", "primaries", "new_primaries", "none"],
        )

        return parser


class ClusterState(EsctlShowJson):
    """Show the cluster state: metadata, routing table, nodes, blocks... Big on large clusters: filter it with --metric and --index."""

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.cluster.state(metric=parsed_args.metric, index=parsed_args.index)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "--metric",
            help="Comma-separated list of the parts to return: blocks, metadata, nodes, routing_table, routing_nodes, master_node, version",
        )
        parser.add_argument("--index", help="Comma-separated list or wildcard expression of the indices to return")
        return parser


class ClusterPendingTasks(EsctlLister):
    """List the cluster-level changes not executed yet, like index creations or shard allocations, with their priority."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        tasks = self.es.cluster.pending_tasks().body.get("tasks", [])

        return JSONToCliffFormatter(tasks).format_for_lister(
            columns=[("insert_order",), ("priority",), ("source",), ("time_in_queue",), ("executing",)],
        )


class ClusterRemoteInfo(EsctlShowJson):
    """Show the remote clusters configured for cross-cluster search and replication, and whether they are connected."""

    # Top-level keys are the aliases of the remote clusters
    leading_id = True

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.cluster.remote_info()


class ClusterReroute(EsctlAction):
    """Move, cancel or allocate shards with the commands of --body, or retry the allocations that failed too many times."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.cluster.reroute(
            body=self.read_body(parsed_args, required=False),
            dry_run=parsed_args.dry_run or None,
            explain=parsed_args.explain or None,
            retry_failed=parsed_args.retry_failed or None,
            metric=parsed_args.metric,
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_body_argument(super().get_parser(prog_name), required=False)
        parser.add_argument(
            "--dry-run", action="store_true", help="Simulate the commands and show the resulting cluster state"
        )
        parser.add_argument("--explain", action="store_true", help="Explain why each command can or can't run")
        parser.add_argument(
            "--retry-failed",
            action="store_true",
            help="Retry allocating the shards whose allocation failed too many times (index.allocation.max_retries)",
        )
        parser.add_argument(
            "--metric",
            help="Comma-separated list of the parts of the cluster state to return, like `none` (default: all of them)",
        )
        return parser


class ClusterVotingExclusionsAdd(EsctlAction):
    """Exclude master-eligible nodes from the voting configuration, before removing them from the cluster."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.cluster.post_voting_config_exclusions(
            node_names=parsed_args.node_names,
            node_ids=parsed_args.node_ids,
            timeout=parsed_args.timeout,
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        nodes = parser.add_mutually_exclusive_group(required=True)
        nodes.add_argument(
            "--node-names", metavar="NAMES", help="Comma-separated list of the names of the nodes to exclude"
        )
        nodes.add_argument("--node-ids", metavar="IDS", help="Comma-separated list of the IDs of the nodes to exclude")
        parser.add_argument(
            "--timeout", help="How long to wait for the nodes to leave the voting configuration, like `30s`"
        )
        return parser


class ClusterVotingExclusionsClear(EsctlAction):
    """Clear the voting configuration exclusions, once the excluded nodes left the cluster."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.cluster.delete_voting_config_exclusions(
            wait_for_removal=False if parsed_args.no_wait_for_removal else None,
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "--no-wait-for-removal",
            action="store_true",
            help="Clear the exclusions even if the excluded nodes are still in the cluster",
        )
        return parser
