import argparse
from typing import Any

from typing_extensions import override

from esctl.commands import EsctlLister, ListerResult
from esctl.formatter import JSONToCliffFormatter

# Elasticsearch has no security API when its security is disabled
SECURITY_FEATURES = "the Elasticsearch security features, disabled on this cluster (`xpack.security.enabled`)"


class SecurityRolesGet(EsctlLister):
    """Retrieves roles in the native realm."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        with self.elasticsearch_only("/_security/role", elasticsearch_requirement=SECURITY_FEATURES):
            response = self.es.security.get_role(name=parsed_args.roles)
        roles = self.transform(self._sort_and_order_dict(response.body))

        return JSONToCliffFormatter(roles).format_for_lister(
            columns=[
                ("role",),
                ("cluster", "Cluster-level permissions"),
                ("indices", "Index-level permissions"),
                ("applications",),
                ("run_as",),
            ],
        )

    def transform(self, raw_roles: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        roles = []

        for role_name, role_definition in raw_roles.items():
            role_definition["cluster"] = ", ".join(role_definition.get("cluster", []))
            roles.append({"role": role_name, **role_definition})

        return roles

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)

        parser.add_argument(
            "roles",
            help=("A comma-separated list of roles"),
            nargs="?",
            default=None,
        )

        return parser
