import argparse
import datetime as dt
from typing import Any

from elastic_transport import ObjectApiResponse
from typing_extensions import override

from esctl.commands import EsctlAction, EsctlLister, ListerResult
from esctl.formatter import JSONToCliffFormatter


class DanglingList(EsctlLister):
    """List the dangling indices: indices found on node disks but not in the cluster state."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        response = self.es.dangling_indices.list_dangling_indices()
        indices = [
            {
                "index_name": index.get("index_name"),
                "index_uuid": index.get("index_uuid"),
                "creation_date": self._creation_date(index.get("creation_date_millis")),
                "node_ids": ", ".join(index.get("node_ids", [])),
            }
            for index in response.body.get("dangling_indices", [])
        ]

        return JSONToCliffFormatter(indices).format_for_lister(
            columns=[("index_name", "Index"), ("index_uuid", "UUID"), ("creation_date",), ("node_ids", "Node IDs")],
        )

    @staticmethod
    def _creation_date(millis: int | None) -> str | None:
        if millis is None:
            return None
        return dt.datetime.fromtimestamp(millis / 1000, tz=dt.UTC).isoformat()


class DanglingAction(EsctlAction):
    """A command acting on a dangling index, which can lose data."""

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("index_uuid", help="The UUID of the dangling index (see `dangling list`)")
        parser.add_argument(
            "--accept-data-loss",
            action="store_true",
            required=True,
            help="Required: acknowledge that the operation can lose data",
        )
        return parser


class DanglingImport(DanglingAction):
    """Import a dangling index into the cluster. Its data may be older than the cluster's or conflict with it."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.dangling_indices.import_dangling_index(
            index_uuid=parsed_args.index_uuid, accept_data_loss=parsed_args.accept_data_loss
        )


class DanglingDelete(DanglingAction):
    """Delete a dangling index from the disks of the nodes."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.dangling_indices.delete_dangling_index(
            index_uuid=parsed_args.index_uuid, accept_data_loss=parsed_args.accept_data_loss
        )
