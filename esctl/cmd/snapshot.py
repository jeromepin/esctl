import argparse
from typing import Any

from elastic_transport import ObjectApiResponse
from typing_extensions import override

from esctl.commands import EsctlAction, EsctlLister, EsctlShowJson, ListerResult, add_body_argument
from esctl.formatter import JSONToCliffFormatter
from esctl.utils import Color


class SnapshotList(EsctlLister):
    """Returns all snapshots in a specific repository."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        snapshots = self.transform(
            self.rows(self.es.cat.snapshots(repository=parsed_args.repository, format="json")),
        )

        return JSONToCliffFormatter(snapshots).format_for_lister(
            columns=[
                ("id"),
                ("status"),
                ("start_time"),
                ("end_time"),
                ("duration"),
                ("indices"),
                ("successful_shards"),
                ("failed_shards"),
                ("total_shards"),
            ],
        )

    def transform(self, snapshots: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not self.uses_table_formatter():
            return snapshots

        for idx in range(len(snapshots)):
            if snapshots[idx].get("status") == "PARTIAL":
                snapshots[idx]["status"] = Color.colorize(
                    snapshots[idx].get("status"),
                    Color.YELLOW,
                )
                snapshots[idx]["failed_shards"] = Color.colorize(
                    snapshots[idx].get("failed_shards"),
                    Color.RED,
                )
            elif snapshots[idx].get("status") == "IN_PROGRESS":
                snapshots[idx]["status"] = Color.colorize(
                    snapshots[idx].get("status"),
                    Color.CYAN,
                )

        return snapshots

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "repository",
            help=("Comma-separated list or wildcard expression of repository names used to limit the request."),
        )

        return parser


def add_repository_and_snapshot_arguments(
    parser: argparse.ArgumentParser, snapshot_help: str
) -> argparse.ArgumentParser:
    parser.add_argument("repository", help="The repository name")
    parser.add_argument("snapshot", help=snapshot_help)
    return parser


class SnapshotCreate(EsctlAction):
    """Create a snapshot. Without --body, it contains every index and data stream, and the cluster state."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.snapshot.create(
            repository=parsed_args.repository,
            snapshot=parsed_args.snapshot,
            # Omitted rather than false: the default of the API
            wait_for_completion=parsed_args.wait or None,
            body=self.read_body(parsed_args, required=False),
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_repository_and_snapshot_arguments(
            super().get_parser(prog_name), "The name of the snapshot to create"
        )
        parser.add_argument("--wait", action="store_true", help="Wait for the snapshot to complete before returning")
        # The body selects what goes in the snapshot: `indices`, `include_global_state`, `metadata`, `partial`...
        return add_body_argument(parser, required=False)


class SnapshotDelete(EsctlAction):
    """Delete snapshots."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.snapshot.delete(repository=parsed_args.repository, snapshot=parsed_args.snapshot)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        return add_repository_and_snapshot_arguments(
            super().get_parser(prog_name), "Comma-separated list or wildcard expression of the snapshots to delete"
        )


class SnapshotRestore(EsctlAction):
    """Restore a snapshot. Without --body, it restores every index and data stream of the snapshot, without the cluster state."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.snapshot.restore(
            repository=parsed_args.repository,
            snapshot=parsed_args.snapshot,
            # Omitted rather than false: the default of the API
            wait_for_completion=parsed_args.wait or None,
            body=self.read_body(parsed_args, required=False),
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_repository_and_snapshot_arguments(
            super().get_parser(prog_name), "The name of the snapshot to restore"
        )
        parser.add_argument("--wait", action="store_true", help="Wait for the restore to complete before returning")
        # The body selects what to restore and how: `indices`, `rename_pattern`, `rename_replacement`, `index_settings`...
        return add_body_argument(parser, required=False)


class SnapshotStatus(EsctlLister):
    """Show the shards progress of snapshots: the running ones by default."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        response = self.es.snapshot.status(repository=parsed_args.repository, snapshot=parsed_args.snapshot)
        statuses = [
            {
                "snapshot": status.get("snapshot"),
                "repository": status.get("repository"),
                "state": status.get("state"),
                "shards.done": status.get("shards_stats", {}).get("done"),
                "shards.failed": status.get("shards_stats", {}).get("failed"),
                "shards.total": status.get("shards_stats", {}).get("total"),
                "size_in_bytes": status.get("stats", {}).get("total", {}).get("size_in_bytes"),
            }
            for status in response.body.get("snapshots", [])
        ]

        return JSONToCliffFormatter(statuses).format_for_lister(
            columns=[
                ("snapshot",),
                ("repository",),
                ("state",),
                ("shards.done",),
                ("shards.failed",),
                ("shards.total",),
                ("size_in_bytes", "Size In Bytes"),
            ],
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "repository", nargs="?", help="The repository name (default: the running snapshots of every repository)"
        )
        parser.add_argument(
            "snapshot", nargs="?", help="Comma-separated list of snapshot names (requires the repository)"
        )
        return parser


class SnapshotClone(EsctlAction):
    """Clone indices of a snapshot into a new snapshot of the same repository."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.snapshot.clone(
            repository=parsed_args.repository,
            snapshot=parsed_args.source,
            target_snapshot=parsed_args.target,
            indices=parsed_args.indices,
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("repository", help="The repository name")
        parser.add_argument("source", help="The name of the snapshot to clone")
        parser.add_argument("target", help="The name of the new snapshot")
        parser.add_argument(
            "--indices",
            default="*",
            help="Comma-separated list or wildcard expression of the indices to clone (default: all of them)",
        )
        return parser


class SnapshotShow(EsctlShowJson):
    """Show a snapshot: its indices, state, timing, shards and failures."""

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        response = self.es.snapshot.get(repository=parsed_args.repository, snapshot=parsed_args.snapshot)
        # The API returns a list of snapshots: show the one requested
        snapshots = response.body.get("snapshots") or [{}]
        return ObjectApiResponse(body=snapshots[0], meta=response.meta)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        return add_repository_and_snapshot_arguments(super().get_parser(prog_name), "The snapshot name")
