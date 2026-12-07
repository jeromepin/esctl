import stat

import pytest

from esctl.config import ConfigFileParser, Settings, default_configuration_path, dump_yaml
from esctl.exceptions import ConfigurationError


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("clusters: {}\ncontexts: {}\nfoo: 1\n", "Invalid configuration at 'foo': Extra inputs are not permitted"),
        (
            "clusters:\n  c:\n    servers: nope\ncontexts: {}\n",
            "Invalid configuration at 'clusters.c.servers': Input should be a valid list",
        ),
        ("contexts: {}\n", "Invalid configuration at 'clusters': Field required"),
        (
            "settings:\n  timeout: soon\nclusters: {}\ncontexts: {}\n",
            "'settings.timeout': Input should be a valid integer",
        ),
    ],
)
def test_schema_errors_are_reported_with_their_path(tmp_path, caplog, content, expected):
    path = tmp_path / "esctlrc"
    path.write_text(content)

    with pytest.raises(ConfigurationError, match="doesn't match expected schema"):
        ConfigFileParser().load_configuration(str(path))

    assert expected in caplog.text


def test_invalid_yaml_raises_a_configuration_error(tmp_path):
    path = tmp_path / "esctlrc"
    path.write_text("clusters: [\n")

    with pytest.raises(ConfigurationError, match="Cannot read YAML"):
        ConfigFileParser().load_configuration(str(path))


def test_a_config_file_must_hold_a_mapping(tmp_path):
    path = tmp_path / "esctlrc"
    path.write_text("- clusters\n")

    with pytest.raises(ConfigurationError, match="doesn't hold a YAML mapping"):
        ConfigFileParser().load_configuration(path)


def test_yaml_1_1_booleans_are_booleans(tmp_path):
    path = tmp_path / "esctlrc"
    path.write_text(BASE + "contexts:\n  a:\n    cluster: c\nsettings:\n  no_check_certificate: yes\n")
    parser = ConfigFileParser()
    parser.load_configuration(path)

    assert parser.create_context("a").settings.no_check_certificate is True


def test_the_cli_exits_with_1_on_an_invalid_config(run_esctl, tmp_path):
    path = tmp_path / "esctlrc"
    path.write_text("clusters: {}\ncontexts: {}\nfoo: 1\n")

    result = run_esctl("config", "context", "list", config=path)

    assert result.code == 1
    assert "doesn't match expected schema" in result.err


def load(tmp_path, content):
    path = tmp_path / "esctlrc"
    path.write_text(content)
    parser = ConfigFileParser()
    parser.load_configuration(str(path))
    return parser


BASE = """
clusters:
  c:
    servers: [https://localhost:9200]
users:
  u:
    username: bob
    password: pw
"""


def test_unknown_context_names_the_known_ones(tmp_path):
    parser = load(tmp_path, BASE + "contexts:\n  a:\n    cluster: c\n")

    with pytest.raises(ConfigurationError, match=r"Unknown context `nope`.*: a"):
        parser.create_context("nope")


def test_missing_default_context_asks_for_one(tmp_path):
    parser = load(tmp_path, BASE + "contexts:\n  a:\n    cluster: c\n")

    with pytest.raises(ConfigurationError, match="No context selected"):
        parser.create_context(None)


def test_unknown_user_is_an_error_instead_of_silently_unauthenticated(tmp_path):
    parser = load(tmp_path, BASE + "contexts:\n  a:\n    cluster: c\n    user: typo\n")

    with pytest.raises(ConfigurationError, match=r"requires a user named `typo`.*: u"):
        parser.create_context("a")


def test_context_without_user_has_no_user(tmp_path):
    parser = load(tmp_path, BASE + "contexts:\n  a:\n    cluster: c\n")

    assert parser.create_context("a").user is None


@pytest.mark.parametrize(
    ("cluster", "expected"),
    [
        ("settings: {}", "'clusters.c.servers': Field required"),
        ("servers: []", "'clusters.c.servers': List should have at least 1 item"),
    ],
)
def test_clusters_need_at_least_one_server(tmp_path, caplog, cluster, expected):
    path = tmp_path / "esctlrc"
    path.write_text(f"clusters:\n  c:\n    {cluster}\ncontexts: {{}}\n")

    with pytest.raises(ConfigurationError):
        ConfigFileParser().load_configuration(str(path))

    assert expected in caplog.text


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    return home


def test_the_default_config_is_created_in_the_xdg_config_directory(home):
    parser = ConfigFileParser()
    parser.load_configuration()

    assert parser.path == home / ".config" / "esctl" / "config.yml"
    assert parser.path.is_file()
    assert parser.config.default_context == "localhost"


@pytest.mark.usefixtures("home")
def test_the_default_config_is_readable_by_its_owner_only():
    parser = ConfigFileParser()
    parser.load_configuration()

    assert stat.S_IMODE(parser.path.stat().st_mode) == 0o600
    assert stat.S_IMODE(parser.path.parent.stat().st_mode) == 0o700


@pytest.mark.usefixtures("home")
def test_xdg_config_home_is_followed(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))

    assert default_configuration_path() == tmp_path / "xdg" / "esctl" / "config.yml"


def test_a_relative_xdg_config_home_is_ignored(home, monkeypatch):
    # The XDG specification requires an absolute path
    monkeypatch.setenv("XDG_CONFIG_HOME", "relative")

    assert default_configuration_path() == home / ".config" / "esctl" / "config.yml"


def test_the_legacy_esctlrc_is_read_when_only_it_exists(home):
    (home / ".esctlrc").write_text(BASE + "contexts:\n  a:\n    cluster: c\n")

    assert default_configuration_path() == home / ".esctlrc"

    xdg = home / ".config" / "esctl" / "config.yml"
    xdg.parent.mkdir(parents=True)
    xdg.write_text(BASE + "contexts:\n  b:\n    cluster: c\n")

    assert default_configuration_path() == xdg


def test_contexts_require_a_cluster(tmp_path, caplog):
    path = tmp_path / "esctlrc"
    path.write_text(BASE + "contexts:\n  a:\n    user: u\n")

    with pytest.raises(ConfigurationError):
        ConfigFileParser().load_configuration(path)

    assert "'contexts.a.cluster': Field required" in caplog.text


def test_booleans_are_not_read_from_strings(tmp_path, caplog):
    path = tmp_path / "esctlrc"
    path.write_text(BASE + "contexts: {}\nsettings:\n  no_check_certificate: 'yes'\n")

    with pytest.raises(ConfigurationError):
        ConfigFileParser().load_configuration(path)

    assert "'settings.no_check_certificate': Input should be a valid boolean" in caplog.text


@pytest.mark.parametrize(
    ("global_settings", "cluster_settings", "expected"),
    [
        ({"timeout": 5}, {}, Settings(timeout=5)),
        ({"timeout": 5}, {"timeout": 10}, Settings(timeout=10)),
        # A setting the cluster doesn't set keeps the global value, even when it has a default
        ({"no_check_certificate": True}, {"timeout": 10}, Settings(no_check_certificate=True, timeout=10)),
        ({"no_check_certificate": True}, {"no_check_certificate": False}, Settings(no_check_certificate=False)),
    ],
)
def test_cluster_settings_override_global_settings(tmp_path, global_settings, cluster_settings, expected):
    path = tmp_path / "esctlrc"
    path.write_text(
        dump_yaml(
            {
                "settings": global_settings,
                "clusters": {"c": {"servers": ["https://localhost:9200"], "settings": cluster_settings}},
                "contexts": {"a": {"cluster": "c"}},
            }
        )
    )
    parser = ConfigFileParser()
    parser.load_configuration(path)

    assert parser.create_context("a").settings == expected


def test_passwords_are_kept_out_of_the_logs(run_esctl, tmp_path):
    log_file = tmp_path / "esctl.log"

    run_esctl("--log-file", str(log_file), "-v", "-v", "-v", "config", "context", "list")

    assert "Using default context" in log_file.read_text()
    assert "secret" not in log_file.read_text()


def test_config_schema_describes_the_config_file(run_esctl):
    result = run_esctl("config", "schema")

    assert result.code == 0, result.err
    schema = result.json()
    assert schema["title"] == "esctl configuration"
    assert set(schema["required"]) == {"clusters", "contexts"}
    assert "default-context" in schema["properties"]
    assert schema["additionalProperties"] is False
