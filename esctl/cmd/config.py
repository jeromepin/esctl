import argparse
import json
from typing import Any

import yaml
from typing_extensions import override

from esctl.commands import EsctlCommand, EsctlLister, ListerResult
from esctl.config import Config
from esctl.formatter import JSONToCliffFormatter
from esctl.utils import Color


class ConfigClusterList(EsctlLister):
    """List all configured clusters."""

    requires_cluster = False

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        clusters = [
            {"name": name, "servers": "\n".join(cluster.servers)}
            for name, cluster in self.esctl.config.clusters.items()
        ]

        return JSONToCliffFormatter(clusters).format_for_lister(
            columns=[("name"), ("servers")],
        )


class ConfigContextList(EsctlLister):
    """List all contexts."""

    requires_cluster = False

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        contexts = [
            {"name": name, "user": context.user, "cluster": context.cluster}
            for name, context in self.esctl.config.contexts.items()
        ]

        return JSONToCliffFormatter(self.transform(contexts)).format_for_lister(
            columns=[("name"), ("user"), ("cluster")],
        )

    def transform(self, raw_contexts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not self.uses_table_formatter():
            return raw_contexts

        modified_contexts = []

        for context in raw_contexts:
            if context.get("name") == self.esctl.config.default_context:
                for context_attribute_name, context_attribute_value in context.items():
                    context[context_attribute_name] = Color.colorize(
                        context_attribute_value,
                        Color.UNDERLINE,
                    )

            modified_contexts.append(context)

        return modified_contexts


class ConfigContextSet(EsctlCommand):
    """Set the default context."""

    requires_cluster = False

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> None:
        parser = self.esctl.config_file_parser
        # Change the file as written by the user, not the loaded configuration
        parser.write_config_file({**parser.document, "default-context": parsed_args.context})

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "context",
            help=("Context to set as default"),
            choices=list(self.esctl.config.contexts),
        )

        return parser


class ConfigSchema(EsctlCommand):
    """Print the JSON Schema of the config file, for editors to validate and complete it."""

    requires_cluster = False

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> None:
        self.print_output(json.dumps(Config.model_json_schema(by_alias=True), indent=2))


class ConfigShow(EsctlCommand):
    """Print the config."""

    requires_cluster = False

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> None:
        self.print_output(
            yaml.safe_dump(
                self.esctl.config_file_parser.document,
                None,
                default_flow_style=False,
                sort_keys=False,
                width=500,
            ),
        )


class ConfigUserList(EsctlLister):
    """List all configured users."""

    requires_cluster = False

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        users = [
            {"name": name, "username": user.username, "password": user.password}
            for name, user in self.esctl.config.users.items()
        ]

        return JSONToCliffFormatter(users).format_for_lister(
            columns=[("name"), ("username"), ("password")],
        )
