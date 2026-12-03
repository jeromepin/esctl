import argparse
from typing import Any

from elastic_transport import ObjectApiResponse
from typing_extensions import override

from esctl.commands import EsctlAction, EsctlShowJson, add_body_argument


def keyed_by_name(response: ObjectApiResponse[Any], key: str, value: str) -> ObjectApiResponse[Any]:
    """Turn `{key: [{"name": ..., value: ...}]}` into `{name: value}`: one block per template, named after it."""
    body = {item["name"]: item[value] for item in response.body.get(key, [])}
    return ObjectApiResponse(body=body, meta=response.meta)


class TemplateShow(EsctlShowJson):
    """A command showing templates, keyed by their names."""

    leading_id = True

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "name",
            nargs="?",
            help="Comma-separated list or wildcard expression of the template names (default: all of them)",
        )
        return parser


class TemplateSet(EsctlAction):
    """A command creating or replacing a template from a JSON body."""

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("name", help="The template name")
        parser.add_argument(
            "--create", action="store_true", help="Fail if the template exists, instead of replacing it"
        )
        return add_body_argument(parser, required=True)


class TemplateDelete(EsctlAction):
    """A command deleting templates."""

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("name", help="Comma-separated list or wildcard expression of the template names")
        return parser


class TemplateIndexGet(TemplateShow):
    """Show the index templates (composable templates, set with `template index set`)."""

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return keyed_by_name(
            self.es.indices.get_index_template(name=parsed_args.name), "index_templates", "index_template"
        )


class TemplateIndexSet(TemplateSet):
    """Create or replace an index template, from a JSON body: `{"index_patterns": [...], "composed_of": [...], "template": {...}}`."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        body = self.read_body(parsed_args)
        return self.es.indices.put_index_template(name=parsed_args.name, create=parsed_args.create or None, body=body)


class TemplateIndexDelete(TemplateDelete):
    """Delete index templates."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.delete_index_template(name=parsed_args.name)


class TemplateIndexSimulate(EsctlShowJson):
    """Show the settings, mappings and aliases an index template gives, from its name or from a JSON body of a template to test."""

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        if parsed_args.name is None and parsed_args.body is None:
            msg = "Give the name of an index template, or the template to simulate with --body"
            raise ValueError(msg)

        return self.es.indices.simulate_template(
            name=parsed_args.name, body=self.read_body(parsed_args, required=False)
        )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("name", nargs="?", help="The name of an existing index template to simulate")
        parser.add_argument(
            "--body",
            metavar="PATH",
            help="Path to the JSON template to simulate, `-` for stdin. With a name, it replaces that template in the simulation",
        )
        return parser


class TemplateComponentGet(TemplateShow):
    """Show the component templates, the building blocks of index templates."""

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return keyed_by_name(
            self.es.cluster.get_component_template(name=parsed_args.name), "component_templates", "component_template"
        )


class TemplateComponentSet(TemplateSet):
    """Create or replace a component template, from a JSON body: `{"template": {"settings": ..., "mappings": ..., "aliases": ...}}`."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        body = self.read_body(parsed_args)
        return self.es.cluster.put_component_template(
            name=parsed_args.name, create=parsed_args.create or None, body=body
        )


class TemplateComponentDelete(TemplateDelete):
    """Delete component templates. Index templates using them must be deleted or changed first."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.cluster.delete_component_template(name=parsed_args.name)


class TemplateLegacyGet(TemplateShow):
    """Show the legacy index templates (`_template` API, replaced by index templates)."""

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.get_template(name=parsed_args.name)


class TemplateLegacySet(TemplateSet):
    """Create or replace a legacy index template, from a JSON body: `{"index_patterns": [...], "settings": ..., "mappings": ...}`."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        body = self.read_body(parsed_args)
        return self.es.indices.put_template(name=parsed_args.name, create=parsed_args.create or None, body=body)


class TemplateLegacyDelete(TemplateDelete):
    """Delete legacy index templates."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        return self.es.indices.delete_template(name=parsed_args.name)
