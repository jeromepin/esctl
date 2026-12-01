import argparse
from typing import Any

from elastic_transport import ObjectApiResponse
from typing_extensions import override

from esctl.commands import EsctlAction, EsctlLister, EsctlShowJson, ListerResult, add_body_argument
from esctl.formatter import JSONToCliffFormatter

LIFECYCLE_API = "/_data_stream/{name}/_lifecycle"


class DataStreamCommand(EsctlAction):
    """A command acting on data streams."""

    name_help = "Comma-separated list or wildcard expression of data stream names"

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("name", help=self.name_help)
        return parser


class DataStreamList(EsctlLister):
    """List the data streams: their status, template, generation and backing indices."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        data_streams = [
            {
                "name": data_stream.get("name"),
                "status": data_stream.get("status"),
                "template": data_stream.get("template"),
                "generation": data_stream.get("generation"),
                "indices": len(data_stream.get("indices", [])),
                "timestamp_field": (data_stream.get("timestamp_field") or {}).get("name"),
            }
            for data_stream in self.es.indices.get_data_stream(name=parsed_args.name).body.get("data_streams", [])
        ]

        return JSONToCliffFormatter(data_streams).format_for_lister(
            columns=[
                ("name",),
                ("status",),
                ("template",),
                ("generation",),
                ("indices", "Backing Indices"),
                ("timestamp_field",),
            ],
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "name",
            nargs="?",
            help="Comma-separated list or wildcard expression of data stream names (default: all of them)",
        )
        return parser


class DataStreamCreate(DataStreamCommand):
    """Create a data stream. A matching index template with `data_stream` enabled must exist."""

    name_help = "The data stream name"

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.create_data_stream(name=parsed_args.name)


class DataStreamDelete(DataStreamCommand):
    """Delete data streams, with their backing indices."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.delete_data_stream(name=parsed_args.name)


class DataStreamStats(EsctlLister):
    """Show the statistics of the data streams: backing indices, store size and latest @timestamp."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        response = self.es.indices.data_streams_stats(name=parsed_args.name, human=True)

        return JSONToCliffFormatter(response.body.get("data_streams", [])).format_for_lister(
            columns=[
                ("data_stream",),
                ("backing_indices",),
                ("store_size",),
                ("maximum_timestamp", "Maximum @timestamp"),
            ],
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "name",
            nargs="?",
            help="Comma-separated list or wildcard expression of data stream names (default: all of them)",
        )
        return parser


class DataStreamModify(EsctlAction):
    """Add or remove backing indices of data streams, from a JSON body: `{"actions": [{"add_backing_index": {...}}]}`.

    OpenSearch supports it since 3.8.
    """

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        body = self.read_body(parsed_args)
        with self.elasticsearch_only("/_data_stream/_modify", requirement="Elasticsearch or OpenSearch 3.8+"):
            return self.es.indices.modify_data_stream(body=body)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        return add_body_argument(super().get_parser(prog_name), required=True)


class DataStreamLifecycleGet(EsctlShowJson):
    """Show the lifecycle of data streams (retention, downsampling), keyed by data stream. Elasticsearch only."""

    leading_id = True

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        with self.elasticsearch_only(LIFECYCLE_API):
            response = self.es.indices.get_data_lifecycle(name=parsed_args.name)
        body = {item["name"]: item.get("lifecycle", {}) for item in response.body.get("data_streams", [])}
        return ObjectApiResponse(body=body, meta=response.meta)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "name", help="Comma-separated list or wildcard expression of data stream names (`*` for all)"
        )
        return parser


class DataStreamLifecycleSet(DataStreamCommand):
    """Set the lifecycle of data streams, from --data-retention or a JSON body. Elasticsearch only."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        body = self.read_body(parsed_args, required=False) or {}
        if parsed_args.data_retention is not None:
            body = {**body, "data_retention": parsed_args.data_retention}
        if not body:
            msg = "Give the lifecycle with --data-retention or --body"
            raise ValueError(msg)

        with self.elasticsearch_only(LIFECYCLE_API):
            return self.es.indices.put_data_lifecycle(name=parsed_args.name, body=body)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("--data-retention", metavar="DURATION", help="How long to keep the data, like `7d`")
        return add_body_argument(parser, required=False)


class DataStreamLifecycleDelete(DataStreamCommand):
    """Remove the lifecycle of data streams: their data is kept forever. Elasticsearch only."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        with self.elasticsearch_only(LIFECYCLE_API):
            return self.es.indices.delete_data_lifecycle(name=parsed_args.name)


class DataStreamLifecycleExplain(EsctlShowJson):
    """Show where the backing indices are in their data stream lifecycle, keyed by index. Elasticsearch only."""

    leading_id = True

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        with self.elasticsearch_only("/{index}/_lifecycle/explain"):
            response = self.es.indices.explain_data_lifecycle(index=parsed_args.index)
        return ObjectApiResponse(body=response.body.get("indices", {}), meta=response.meta)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "index", help="Comma-separated list or wildcard expression of data streams or backing indices"
        )
        return parser


class DataStreamPromote(DataStreamCommand):
    """Promote a replicated data stream (cross-cluster replication) to a regular one. Elasticsearch only."""

    name_help = "The data stream name"

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        with self.elasticsearch_only("/_data_stream/_promote/{name}"):
            return self.es.indices.promote_data_stream(name=parsed_args.name)


class DataStreamMigrate(DataStreamCommand):
    """Turn an index alias into a data stream of the same name. Elasticsearch only."""

    name_help = "The alias name. A matching index template with `data_stream` enabled must exist"

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        with self.elasticsearch_only("/_data_stream/_migrate/{name}"):
            return self.es.indices.migrate_to_data_stream(name=parsed_args.name)
