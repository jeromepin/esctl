import argparse
from typing import Any

from elastic_transport import ObjectApiResponse
from typing_extensions import override

from esctl.commands import EsctlAction, EsctlLister, ListerResult, add_body_argument
from esctl.formatter import JSONToCliffFormatter


class AliasList(EsctlLister):
    """List all aliases."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        aliases = self.rows(self.es.cat.aliases(name=parsed_args.alias, format="json"))

        return JSONToCliffFormatter(aliases).format_for_lister(
            columns=[("index",), ("alias",)],
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "alias",
            help="A comma-separated list of alias names to return",
            default=None,
            nargs="?",
        )

        return parser


class AliasAdd(EsctlAction):
    """Add an alias to indices, with the filter and routing of an optional --body."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.put_alias(
            index=parsed_args.index, name=parsed_args.alias, body=self.read_body(parsed_args, required=False)
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "index", help="Comma-separated list or wildcard expression of the indices to add the alias to"
        )
        parser.add_argument("alias", help="Name of the alias")
        return add_body_argument(parser, required=False)


class AliasDelete(EsctlAction):
    """Remove an alias from indices."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.delete_alias(index=parsed_args.index, name=parsed_args.alias)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "index", help="Comma-separated list or wildcard expression of the indices to remove the alias from"
        )
        parser.add_argument("alias", help="Comma-separated list or wildcard expression of the aliases to remove")
        return parser


class AliasUpdate(EsctlAction):
    """Add, remove and move aliases in one atomic operation, from the `actions` of a --body."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.update_aliases(body=self.read_body(parsed_args))

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        return add_body_argument(super().get_parser(prog_name), required=True)
