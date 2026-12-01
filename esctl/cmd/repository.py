import argparse
from typing import Any

from elastic_transport import ObjectApiResponse
from typing_extensions import override

from esctl.commands import (
    EsctlAction,
    EsctlCommand,
    EsctlLister,
    EsctlShowOne,
    ListerResult,
    ShowOneResult,
    add_body_argument,
)
from esctl.formatter import JSONToCliffFormatter


class RepositoryList(EsctlLister):
    """Returns information about snapshot repositories registered in the cluster."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        repositories = self.rows(self.es.cat.repositories(format="json"))

        return JSONToCliffFormatter(repositories).format_for_lister(
            columns=[("id"), ("type")],
        )


class RepositoryShow(EsctlShowOne):
    """Returns information about a repository."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ShowOneResult:
        repository = self.es.snapshot.get_repository(
            name=parsed_args.repository,
        ).get(parsed_args.repository)
        self.response = repository

        return JSONToCliffFormatter(repository, pretty_key=self.pretty_keys).to_show_one(
            lines=list(repository.keys()),
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "repository",
            help=("A comma-separated list of repository names"),
        )
        return parser


class RepositoryVerify(EsctlCommand):
    """Verifies a repository."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> None:
        repository = self.es.snapshot.verify_repository(
            name=parsed_args.repository,
        )

        self.print_output(repository)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("repository", help=("A repository name"))
        return parser


class RepositoryCreate(EsctlAction):
    """Register or update a snapshot repository: the body gives its `type` and `settings`."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.snapshot.create_repository(
            name=parsed_args.repository,
            body=self.read_body(parsed_args),
            verify=not parsed_args.no_verify,
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("repository", help="The repository name")
        parser.add_argument(
            "--no-verify",
            action="store_true",
            help="Don't check that every node can access the repository before registering it",
        )
        # Like `{"type": "fs", "settings": {"location": "/mnt/backups"}}`
        return add_body_argument(parser, required=True)


class RepositoryDelete(EsctlAction):
    """Unregister snapshot repositories. Their snapshots stay in the storage."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.snapshot.delete_repository(name=parsed_args.repository)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "repository", help="Comma-separated list or wildcard expression of the repositories to unregister"
        )
        return parser


class RepositoryCleanup(EsctlAction):
    """Delete the data of a repository that no snapshot references anymore."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.snapshot.cleanup_repository(name=parsed_args.repository)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("repository", help="The repository name")
        return parser
