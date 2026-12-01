import argparse
import json
from typing import Any

from elastic_transport import ObjectApiResponse
from typing_extensions import override

from esctl.commands import (
    EsctlAction,
    EsctlCommand,
    EsctlCommandIndex,
    EsctlLister,
    EsctlShowJson,
    ListerResult,
    add_body_argument,
)
from esctl.formatter import JSONToCliffFormatter
from esctl.utils import Color

# Top-level keys of the create index API body
INDEX_CONFIGURATION_KEYS = {"aliases", "mappings", "settings"}


class IndexCreate(EsctlCommand):
    """Create an index.

    Read the index configuration as a JSON document from either stdin or a path.
    """

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> None:
        raw_configuration = self.read_from_file_or_stdin(parsed_args.configuration)
        # No configuration at all: create the index with the cluster's defaults
        configuration = json.loads(raw_configuration) if raw_configuration.strip() else {}

        unknown_keys = set(configuration) - INDEX_CONFIGURATION_KEYS
        if unknown_keys:
            msg = (
                f"Unknown index configuration keys: {', '.join(sorted(unknown_keys))}. "
                f"Expected any of: {', '.join(sorted(INDEX_CONFIGURATION_KEYS))}"
            )
            raise ValueError(msg)

        self.log.info("Creating index %s", parsed_args.index)
        self.print_output(self.es.indices.create(index=parsed_args.index, **configuration))

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("index", help="Name of the index to create")
        parser.add_argument(
            "--configuration",
            metavar="PATH",
            help="Path to the JSON document containing the index configuration (mapping, aliases, settings)",
        )
        return parser


class IndexList(EsctlLister):
    """Returns information about indices: number of primaries and replicas, document counts, disk size, ..."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        indices = self.transform(
            self.rows(self.es.cat.indices(format="json", index=parsed_args.index)),
        )
        return JSONToCliffFormatter(indices).format_for_lister(
            columns=[
                ("index"),
                ("health",),
                ("status"),
                ("uuid", "UUID"),
                ("pri", "Primary"),
                ("rep", "Replica"),
                ("docs.count"),
                ("docs.deleted"),
                ("store.size"),
                ("pri.store.size", "Primary Store Size"),
            ],
        )

    def transform(self, indices: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if self.uses_table_formatter():
            for idx, indice in enumerate(indices):
                if indice.get("health"):
                    indices[idx]["health"] = Color.colorize(
                        indice["health"],
                        getattr(Color, indice["health"].upper()),
                    )

                if indice.get("status") == "close":
                    indices[idx]["status"] = Color.colorize(
                        indice.get("status"),
                        Color.ITALIC,
                    )

        return indices

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "index",
            help="A comma-separated list of index names to limit the returned information",
            nargs="?",
        )
        return parser


class IndexClose(EsctlCommandIndex):
    """Close an index."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> None:
        self.log.info("Closing index %s", parsed_args.index)
        self.print_output(self.es.indices.close(index=parsed_args.index))


class IndexDelete(EsctlCommandIndex):
    """Delete an index."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> None:
        self.log.info("Deleting index %s", parsed_args.index)
        self.print_output(self.es.indices.delete(index=parsed_args.index))


class IndexOpen(EsctlCommandIndex):
    """Open an index."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> None:
        self.log.info("Opening index %s", parsed_args.index)
        self.print_output(self.es.indices.open(index=parsed_args.index))


class IndexReindex(EsctlCommand):
    """Reindex a given index into another one."""

    def _build_request_body(self, args: dict[str, Any]) -> dict[str, Any]:
        return {
            "source": {
                "index": args.get("source_index"),
            },
            "dest": {
                "index": args.get("destination_index"),
                "version_type": args.get("version_type"),
                "op_type": args.get("op_type"),
            },
            "conflicts": args.get("conflicts"),
        }

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> None:
        self.print_output(self.es.reindex(**self._build_request_body(vars(parsed_args))))

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "source_index",
            help="Name of the index to index document from",
        )
        parser.add_argument(
            "destination_index",
            help="Name of the index to index document to",
        )
        parser.add_argument(
            "--conflicts",
            help="Set to `proceed` to continue reindexing even if there are conflicts (default: abort)",
            choices=["abort", "proceed"],
            default="abort",
        )
        parser.add_argument(
            "--version-type",
            help=(
                "The versioning to use for the indexing operation (default: internal), "
                "valid choices are: `internal`, `external`, `external_gt`, `external_gte`"
            ),
            choices=["internal", "external", "external_gt", "external_gte"],
            default="internal",
        )
        parser.add_argument(
            "--op-type",
            help=(
                "Set to `create` to only index documents that do not already exist (default: index), "
                "valid choices are: `index`, `create`"
            ),
            choices=["index", "create"],
            default="index",
        )

        return parser


INDEX_HELP = "Comma-separated list or wildcard expression of index names"


def add_index_argument(parser: argparse.ArgumentParser, *, optional: bool = False) -> argparse.ArgumentParser:
    if optional:
        parser.add_argument("index", nargs="?", default=None, help=f"{INDEX_HELP} (default: all of them)")
    else:
        parser.add_argument("index", help=INDEX_HELP)
    return parser


class IndexShow(EsctlShowJson):
    """Show the aliases, mappings and settings of indices."""

    leading_id = True

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.get(index=parsed_args.index, include_defaults=parsed_args.include_defaults or None)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_index_argument(super().get_parser(prog_name))
        parser.add_argument(
            "--include-defaults", action="store_true", help="Also show the settings left to their default value"
        )
        return parser


class IndexStats(EsctlShowJson):
    """Show statistics of indices: documents, store, indexing, search, merges, refreshes..."""

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.stats(index=parsed_args.index, metric=parsed_args.metric)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_index_argument(super().get_parser(prog_name), optional=True)
        parser.add_argument(
            "--metric",
            help="Comma-separated list of the statistics to return, like docs,store,indexing,search (default: all of them)",
        )
        return parser


class IndexMappingGet(EsctlShowJson):
    """Show the mappings of indices."""

    leading_id = True

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.get_mapping(index=parsed_args.index)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        return add_index_argument(super().get_parser(prog_name))


class IndexMappingSet(EsctlAction):
    """Add fields to the mappings of indices, or change the mapping parameters that can be changed."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.put_mapping(index=parsed_args.index, body=self.read_body(parsed_args))

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_index_argument(super().get_parser(prog_name))
        return add_body_argument(parser, required=True)


class IndexMappingField(EsctlShowJson):
    """Show the mappings of some fields of indices."""

    leading_id = True

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.get_field_mapping(index=parsed_args.index, fields=parsed_args.fields)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_index_argument(super().get_parser(prog_name))
        parser.add_argument("fields", help="Comma-separated list or wildcard expression of field names")
        return parser


class IndexRefresh(EsctlAction):
    """Refresh indices: make the operations done since the last refresh visible to search."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.refresh(index=parsed_args.index)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        return add_index_argument(super().get_parser(prog_name))


class IndexFlush(EsctlAction):
    """Flush indices: write the data of their transaction logs to the Lucene index."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.flush(index=parsed_args.index)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        return add_index_argument(super().get_parser(prog_name))


class IndexForcemerge(EsctlAction):
    """Force merge the segments of indices. Only for indices that don't receive writes anymore."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.forcemerge(
            index=parsed_args.index,
            max_num_segments=parsed_args.max_num_segments,
            only_expunge_deletes=parsed_args.only_expunge_deletes or None,
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_index_argument(super().get_parser(prog_name))
        parser.add_argument(
            "--max-num-segments",
            type=int,
            help="Number of segments to merge to (default: the server decides if a merge is needed)",
        )
        parser.add_argument(
            "--only-expunge-deletes",
            action="store_true",
            help="Only remove the deleted documents of the segments, without merging them",
        )
        return parser


class IndexClearCache(EsctlAction):
    """Clear the caches of indices: all of them, or only the ones given with the options."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.clear_cache(
            index=parsed_args.index,
            fielddata=parsed_args.fielddata or None,
            query=parsed_args.query or None,
            request=parsed_args.request or None,
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_index_argument(super().get_parser(prog_name))
        parser.add_argument("--fielddata", action="store_true", help="Clear the field data cache")
        parser.add_argument("--query", action="store_true", help="Clear the query cache")
        parser.add_argument("--request", action="store_true", help="Clear the request cache")
        return parser


class IndexRollover(EsctlAction):
    """Create a new index for an alias or a data stream, and make it the write index: when --body conditions match, or always."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.rollover(
            alias=parsed_args.alias,
            new_index=parsed_args.new_index,
            dry_run=parsed_args.dry_run or None,
            body=self.read_body(parsed_args, required=False),
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("alias", help="The alias or the data stream to roll over")
        parser.add_argument(
            "new_index", nargs="?", help="Name of the new index (default: the name of the current one, incremented)"
        )
        parser.add_argument("--dry-run", action="store_true", help="Check the conditions without rolling over")
        return add_body_argument(parser, required=False)


class _IndexResize(EsctlAction):
    """Base of shrink, split and clone: copy an index into a new one."""

    # Method of `es.indices`
    api = ""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return getattr(self.es.indices, self.api)(
            index=parsed_args.index,
            target=parsed_args.target,
            body=self.read_body(parsed_args, required=False),
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("index", help="The source index")
        parser.add_argument("target", help="The index to create")
        return add_body_argument(parser, required=False)


class IndexShrink(_IndexResize):
    """Copy an index into a new one with fewer primary shards. The source index must be read-only, its shards on one node."""

    api = "shrink"


class IndexSplit(_IndexResize):
    """Copy an index into a new one with more primary shards. The source index must be read-only."""

    api = "split"


class IndexClone(_IndexResize):
    """Copy an index into a new one with the same number of primary shards. The source index must be read-only."""

    api = "clone"


class IndexBlock(EsctlAction):
    """Block operations on indices: metadata changes, reads, writes, or everything but reading (read_only)."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.add_block(index=parsed_args.index, block=parsed_args.block)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_index_argument(super().get_parser(prog_name))
        parser.add_argument("block", choices=["metadata", "read", "read_only", "write"], help="The operations to block")
        return parser


class IndexSegments(EsctlShowJson):
    """Show the Lucene segments of the shards of indices."""

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.segments(index=parsed_args.index)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        return add_index_argument(super().get_parser(prog_name), optional=True)


class IndexRecovery(EsctlShowJson):
    """Show the recoveries of the shards of indices: ongoing and completed ones."""

    leading_id = True

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.recovery(index=parsed_args.index, active_only=parsed_args.active_only or None)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_index_argument(super().get_parser(prog_name), optional=True)
        parser.add_argument("--active-only", action="store_true", help="Only show the ongoing recoveries")
        return parser


class IndexShardStores(EsctlShowJson):
    """Show the copies of the shards of indices on the nodes, to debug unassigned shards."""

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.shard_stores(index=parsed_args.index, status=parsed_args.status)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_index_argument(super().get_parser(prog_name), optional=True)
        parser.add_argument(
            "--status",
            help="Comma-separated list of the shard health to show: green, yellow, red, all (default: yellow,red)",
        )
        return parser


class IndexResolve(EsctlShowJson):
    """Resolve names and wildcard expressions into the matching indices, aliases and data streams."""

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.resolve_index(name=parsed_args.name)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("name", help="Comma-separated list of names and wildcard expressions to resolve")
        return parser


class IndexAnalyze(EsctlLister):
    """Show the tokens an analyzer produces from a text: with --analyzer and a text, or a --body."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        if parsed_args.text is not None:
            body: Any = {"text": parsed_args.text}
            if parsed_args.analyzer is not None:
                body["analyzer"] = parsed_args.analyzer
        else:
            body = self.read_body(parsed_args)

        response = self.es.indices.analyze(index=parsed_args.index, body=body).body
        if "tokens" not in response:
            msg = "Only the tokens can be displayed: call the API with `esctl raw` to explain the analysis"
            raise ValueError(msg)

        return JSONToCliffFormatter(response["tokens"]).format_for_lister(
            columns=[("token",), ("start_offset", "Start"), ("end_offset", "End"), ("type",), ("position",)],
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("text", nargs="?", help="The text to analyze (default: the --body)")
        parser.add_argument("--index", help="The index of the analyzer, when it is defined in an index")
        parser.add_argument("--analyzer", help="The analyzer to use with the text (default: the standard one)")
        parser.add_argument(
            "--body", metavar="PATH", help="Path to the JSON request body, `-` or none for stdin, when no text is given"
        )
        return parser


class IndexValidateQuery(EsctlShowJson):
    """Check whether a query is valid without running it: a --query-string, or the query of a --body."""

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        body = None if parsed_args.query_string is not None else self.read_body(parsed_args)
        return self.es.indices.validate_query(
            index=parsed_args.index, q=parsed_args.query_string, explain=parsed_args.explain or None, body=body
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_index_argument(super().get_parser(prog_name), optional=True)
        # Not `--q`: argparse would read it as an abbreviation of the global `--quiet`
        parser.add_argument("--query-string", metavar="QUERY", help="A query in the Lucene query string syntax")
        parser.add_argument("--explain", action="store_true", help="Explain why the query is invalid")
        parser.add_argument(
            "--body",
            metavar="PATH",
            help='Path to the JSON request body (`{"query": ...}`), `-` or none for stdin, without --query-string',
        )
        return parser


class IndexDiskUsage(EsctlShowJson):
    """Show the disk usage of each field of indices. Elasticsearch only; expensive on large indices."""

    leading_id = True

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        with self.elasticsearch_only("/<index>/_disk_usage"), self.preview_api():
            return self.es.indices.disk_usage(index=parsed_args.index, run_expensive_tasks=True)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        return add_index_argument(super().get_parser(prog_name))


class IndexFieldUsage(EsctlShowJson):
    """Show how often each field of indices was used by searches since the shards started. Elasticsearch only."""

    leading_id = True

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        with self.elasticsearch_only("/<index>/_field_usage_stats"), self.preview_api():
            return self.es.indices.field_usage_stats(index=parsed_args.index, fields=parsed_args.fields)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_index_argument(super().get_parser(prog_name))
        parser.add_argument(
            "--fields", help="Comma-separated list or wildcard expression of the fields to show (default: all of them)"
        )
        return parser
