class SettingNotFoundError(Exception):
    pass


class ConfigurationError(Exception):
    """The configuration file cannot be used."""


class ExternalCommandError(Exception):
    """A command defined in the configuration file failed."""


class UnsupportedApiError(Exception):
    """The server doesn't have the API a command calls: OpenSearch lacks some Elasticsearch APIs."""
