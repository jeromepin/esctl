import io
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pydantic
from pydantic import BaseModel, ConfigDict, Field
from ruamel.yaml import YAML, CommentedMap, YAMLError

from esctl.exceptions import ConfigurationError

# Read when the configuration file doesn't exist at the XDG location
LEGACY_CONFIGURATION_PATH = Path("~/.esctlrc")


def default_configuration_path() -> Path:
    """`$XDG_CONFIG_HOME/esctl/config.yml`, or `~/.esctlrc` when only this one exists."""
    xdg_config_home = os.environ.get("XDG_CONFIG_HOME", "")
    # The XDG specification requires an absolute path: ignore relative ones
    config_home = Path(xdg_config_home) if Path(xdg_config_home).is_absolute() else Path("~/.config").expanduser()
    path = config_home / "esctl" / "config.yml"

    legacy_path = LEGACY_CONFIGURATION_PATH.expanduser()
    if not path.exists() and legacy_path.exists():
        return legacy_path
    return path


class Model(BaseModel):
    # Unknown keys are typos: reject them. Strict: "yes" is not a boolean, "10" is not an integer.
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Settings(Model):
    no_check_certificate: bool = False
    max_retries: int | None = None
    # Seconds
    timeout: int | None = None


class ExternalCommand(Model):
    run: str = Field(description="Shell command printing the value on its standard output")


class ExternalCredential(Model):
    command: ExternalCommand


class Cluster(Model):
    servers: list[str] = Field(min_length=1)
    settings: Settings = Settings()


class User(Model):
    username: str | None = None
    # Kept out of the logs
    password: str | None = Field(None, repr=False)
    external_username: ExternalCredential | None = Field(None, description="Read the username from a command output")
    external_password: ExternalCredential | None = Field(None, description="Read the password from a command output")


class PreCommand(Model):
    command: str = Field(min_length=1)
    wait_for_exit: bool = True
    # Regular expression
    wait_for_output: str = ""


class ContextDefinition(Model):
    cluster: str
    user: str | None = None
    pre_commands: list[PreCommand] = []


class Config(Model):
    """The configuration file."""

    model_config = ConfigDict(title="esctl configuration")

    settings: Settings = Settings()
    clusters: dict[str, Cluster]
    users: dict[str, User] = {}
    contexts: dict[str, ContextDefinition]
    default_context: str | None = Field(None, alias="default-context")


@dataclass(frozen=True)
class Context:
    """The context selected for the session, with its cluster and user resolved."""

    name: str
    cluster: Cluster
    user: User | None
    # Global settings, overridden by the cluster's
    settings: Settings
    pre_commands: list[PreCommand]


def load_yaml(path: Path) -> dict[str, Any]:
    """The mapping in a YAML file, with plain Python values: empty for an empty file."""
    reader = YAML(typ="safe", pure=True)
    # YAML 1.1: YAML 1.2 reads `yes`, `on` and `off` as strings, and users write them for boolean settings
    reader.version = (1, 1)
    document = reader.load(path)
    if document is None:
        return {}
    if not isinstance(document, dict):
        msg = f"{path} doesn't hold a YAML mapping"
        raise ConfigurationError(msg)
    return document


def dump_yaml(data: object) -> str:
    """Block-style YAML, keeping the key order."""
    # No version on the writer: it would print a `%YAML 1.1` directive
    writer = YAML(typ="safe", pure=True)
    writer.default_flow_style = False
    writer.sort_base_mapping_type_on_output = False
    writer.width = 500
    output = io.StringIO()
    writer.dump(data, output)
    return output.getvalue()


def default_configuration() -> dict[str, Any]:
    return {
        "settings": {},
        "clusters": {"localhost": {"servers": ["http://localhost:9200"]}},
        "users": {},
        "contexts": {"localhost": {"cluster": "localhost"}},
        "default-context": "localhost",
    }


class ConfigFileParser:
    log = logging.getLogger(__name__)

    def __init__(self) -> None:
        # Replaced by load_configuration()
        self.path = default_configuration_path()
        # The file as written by the user, written back when changed by esctl: never add resolved secrets to it
        self.document: dict[str, Any] = {}
        self.config = Config(clusters={}, contexts={})

    def write_config_file(self, document: Mapping[str, Any]) -> None:
        # Users add their cluster credentials to this file: readable by its owner only
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with os.fdopen(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as config_file:
            config_file.write(dump_yaml(dict(document)))

    def set_default_context(self, context_name: str) -> None:
        """Change `default-context` in the file, keeping the user's comments, key order, quoting and anchors."""
        round_trip = YAML()
        round_trip.preserve_quotes = True
        # Never wrap the user's long lines
        round_trip.width = 4096
        # An empty file loads as None
        document = round_trip.load(self.path) or CommentedMap()
        document["default-context"] = context_name
        round_trip.dump(document, self.path)

    def _read_document(self) -> dict[str, Any]:
        if not self.path.is_file():
            self.log.info("%s config file does not exist. Creating a default one...", self.path)
            document = default_configuration()
            self.write_config_file(document)
            return document

        try:
            document = load_yaml(self.path)
        except YAMLError as err:
            msg = f"Cannot read YAML from {self.path}: {err}"
            raise ConfigurationError(msg) from err

        return document

    def load_configuration(self, path: str | Path | None = None) -> Config:
        self.path = default_configuration_path() if path is None else Path(path).expanduser()
        self.log.debug("Trying to load config file : %s", self.path)
        self.document = self._read_document()

        try:
            self.config = Config.model_validate(self.document)
        except pydantic.ValidationError as err:
            errors = err.errors()
        else:
            self.log.debug("Loaded configuration: %s", self.config)
            return self.config

        # Logged out of the except block: one line per error, without traceback
        for error in errors:
            field = ".".join(str(part) for part in error["loc"])
            self.log.error("Invalid configuration at '%s': %s", field, error["msg"])

        msg = f"{self.path} doesn't match expected schema"
        raise ConfigurationError(msg)

    def get_context_information(self, context_name: str) -> Context:
        config = self.config
        definition = config.contexts.get(context_name)
        if definition is None:
            msg = f"Unknown context `{context_name}`. Here are the contexts I know : {', '.join(config.contexts)}"
            raise ConfigurationError(msg)

        user = None
        if definition.user is not None:
            user = config.users.get(definition.user)
            if user is None:
                msg = (
                    f"Malformed context `{context_name}` in configuration file : "
                    f"it requires a user named `{definition.user}` but none could be found ! "
                    f"Here are the users I know : {', '.join(config.users)}"
                )
                raise ConfigurationError(msg)

        cluster = config.clusters.get(definition.cluster)
        if cluster is None:
            msg = (
                f"Malformed context `{context_name}` in configuration file : "
                f"it requires a cluster named `{definition.cluster}` but none could be found ! "
                f"Here are the clusters I know : {', '.join(config.clusters)}"
            )
            raise ConfigurationError(msg)

        # Cluster-level settings override global settings
        settings = config.settings.model_copy(update=cluster.settings.model_dump(exclude_unset=True))

        return Context(context_name, cluster, user, settings, definition.pre_commands)

    def create_context(self, context_name: str | None = None) -> Context:
        if context_name is not None:
            self.log.debug("Using provided context : %s", context_name)
        else:
            context_name = self.config.default_context
            if context_name is None:
                msg = "No context selected: pass --context or set `default-context` in the configuration file."
                raise ConfigurationError(msg)
            self.log.debug("No context provided. Using default context")

        context = self.get_context_information(context_name)
        self.log.debug(context)

        return context
