import argparse
from typing import Any

from elastic_transport import ObjectApiResponse
from typing_extensions import override

from esctl.commands import EsctlAction, EsctlLister, EsctlShowJson, ListerResult, add_body_argument
from esctl.formatter import JSONToCliffFormatter


class PipelineGet(EsctlShowJson):
    """Show ingest pipelines: every one of them, or the ones given."""

    # Pipeline IDs are the top-level keys
    leading_id = True

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.ingest.get_pipeline(id=parsed_args.pipeline)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "pipeline",
            nargs="?",
            help="Comma-separated list or wildcard expression of pipeline IDs (default: all of them)",
        )
        return parser


class PipelineSet(EsctlAction):
    """Create or replace an ingest pipeline: the body gives its `processors`, `description`, `on_failure`..."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.ingest.put_pipeline(id=parsed_args.pipeline, body=self.read_body(parsed_args))

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("pipeline", help="The pipeline ID")
        return add_body_argument(parser, required=True)


class PipelineDelete(EsctlAction):
    """Delete ingest pipelines."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.ingest.delete_pipeline(id=parsed_args.pipeline)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "pipeline", help="Comma-separated list or wildcard expression of the pipeline IDs to delete"
        )
        return parser


class PipelineSimulate(EsctlAction):
    """Run an ingest pipeline on the documents of the body, without indexing them.

    The body gives the `docs`, and the `pipeline` itself when no pipeline ID is given.
    """

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.ingest.simulate(
            id=parsed_args.pipeline,
            verbose=parsed_args.each_processor or None,
            body=self.read_body(parsed_args),
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "pipeline", nargs="?", help="The ID of an existing pipeline (default: the `pipeline` of the body)"
        )
        # Not `--verbose`: esctl's own option
        parser.add_argument(
            "--each-processor", action="store_true", help="Show the document after each processor (verbose mode)"
        )
        return add_body_argument(parser, required=True)


class PipelineGrokPatterns(EsctlLister):
    """List the patterns the grok processor knows."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        patterns = self.es.ingest.processor_grok().body.get("patterns", {})
        rows = [{"name": name, "pattern": pattern} for name, pattern in sorted(patterns.items())]

        return JSONToCliffFormatter(rows).format_for_lister(columns=[("name",), ("pattern",)])
