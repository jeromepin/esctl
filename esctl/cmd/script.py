import argparse
from typing import Any

from elastic_transport import ObjectApiResponse
from typing_extensions import override

from esctl.commands import EsctlAction, EsctlLister, EsctlShowJson, ListerResult, add_body_argument
from esctl.formatter import JSONToCliffFormatter


def add_script_argument(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser.add_argument("script", help="The stored script ID")
    return parser


class ScriptGet(EsctlShowJson):
    """Show a stored script or search template."""

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.get_script(id=parsed_args.script)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        return add_script_argument(super().get_parser(prog_name))


class ScriptSet(EsctlAction):
    """Create or replace a stored script or search template: the body gives the `script` (its `lang` and `source`)."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.put_script(
            id=parsed_args.script, context=parsed_args.script_context, body=self.read_body(parsed_args)
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = add_script_argument(super().get_parser(prog_name))
        # Not `--context`: esctl's own option
        parser.add_argument(
            "--script-context", help="The context the script runs in, to compile it immediately (see `script contexts`)"
        )
        return add_body_argument(parser, required=True)


class ScriptDelete(EsctlAction):
    """Delete a stored script or search template."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.delete_script(id=parsed_args.script)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        return add_script_argument(super().get_parser(prog_name))


class ScriptContexts(EsctlLister):
    """List the contexts scripts can run in, with their methods."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        contexts = self.es.get_script_context().body.get("contexts", [])
        rows = [
            {
                "name": context.get("name"),
                "methods": ", ".join(method.get("name", "") for method in context.get("methods", [])),
            }
            for context in contexts
        ]

        return JSONToCliffFormatter(rows).format_for_lister(columns=[("name",), ("methods",)])


class ScriptLanguages(EsctlLister):
    """List the script languages, with the contexts they can run in."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        response = self.es.get_script_languages().body
        allowed = set(response.get("types_allowed", []))
        rows = [
            {
                "language": language.get("language"),
                "contexts": ", ".join(language.get("contexts", [])),
                # Script types (inline, stored) are allowed for every language or for none
                "types_allowed": ", ".join(sorted(allowed)),
            }
            for language in response.get("language_contexts", [])
        ]

        return JSONToCliffFormatter(rows).format_for_lister(
            columns=[("language",), ("types_allowed", "Types Allowed"), ("contexts",)],
        )


class ScriptPainlessExecute(EsctlAction):
    """Run a Painless script and print its result: the body gives the `script`, and the `context` and `context_setup` to run it in."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        body = self.read_body(parsed_args)
        with self.preview_api():
            return self.es.scripts_painless_execute(body=body)

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        return add_body_argument(super().get_parser(prog_name), required=True)
