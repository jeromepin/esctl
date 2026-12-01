import json
import uuid

import pytest

ES_ONLY = "This command needs Elasticsearch: the server has no"


@pytest.fixture
def unique():
    """A prefix unique to the test, for the names of what it creates."""
    return f"esctl-c-{uuid.uuid4().hex[:8]}"


class DataStreamTemplates:
    """A component template, and an index template composed of it with data streams enabled for `<unique>-*`."""

    def __init__(self, run_esctl, unique, body_file):
        self.run_esctl, self.unique, self.body_file = run_esctl, unique, body_file
        self.component, self.template = f"{unique}-component", f"{unique}-template"

    def create(self):
        component_body = {"template": {"settings": {"number_of_shards": 1, "number_of_replicas": 0}}}
        template_body = {
            "index_patterns": [f"{self.unique}-*"],
            "composed_of": [self.component],
            "data_stream": {},
            "priority": 500,
        }
        set_component = self.run_esctl(
            "template", "component", "set", self.component, "--body", self.body_file(component_body)
        )
        assert set_component.code == 0, set_component.err
        set_template = self.run_esctl(
            "template", "index", "set", self.template, "--body", self.body_file(template_body)
        )
        assert set_template.code == 0, set_template.err

    def delete(self):
        self.run_esctl("data-stream", "delete", f"{self.unique}-*")
        # By name: Elasticsearch refuses to delete indices by wildcard
        indices = f"extra-{self.unique},{self.unique}-logs-000001"
        self.run_esctl("raw", "-X", "DELETE", f"/{indices}?ignore_unavailable=true")
        assert self.run_esctl("template", "index", "delete", self.template).code == 0
        assert self.run_esctl("template", "component", "delete", self.component).code == 0


@pytest.fixture
def templates(run_esctl, unique, body_file):
    templates = DataStreamTemplates(run_esctl, unique, body_file)
    yield templates
    templates.delete()


@pytest.fixture
def data_stream_template(templates):
    templates.create()
    return templates.component, templates.template


def test_component_and_index_templates(run_esctl, data_stream_template, unique):
    component, template = data_stream_template

    components = run_esctl("template", "component", "get", component, "-f", "json")
    assert components.code == 0, components.err
    assert components.json()[component]["template"]["settings"]["index"]["number_of_shards"] == "1"

    templates = run_esctl("template", "index", "get", template, "-f", "json")
    assert templates.code == 0, templates.err
    assert templates.json()[template]["composed_of"] == [component]
    assert templates.json()[template]["index_patterns"] == [f"{unique}-*"]

    simulated = run_esctl("template", "index", "simulate", template, "-f", "json")
    assert simulated.code == 0, simulated.err
    assert simulated.json()["Template"]["settings"]["index"]["number_of_shards"] == "1"


def test_data_stream_lifecycle(run_esctl, data_stream_template, unique, body_file, distribution, server_version):
    name = f"{unique}-app"

    assert run_esctl("data-stream", "create", name).code == 0

    listed = run_esctl("data-stream", "list", name, "-f", "json")
    assert listed.code == 0, listed.err
    assert [(d["Name"], d["Template"], d["Backing Indices"]) for d in listed.json()] == [
        (name, data_stream_template[1], 1)
    ]

    stats = run_esctl("data-stream", "stats", name, "-f", "json")
    assert stats.code == 0, stats.err
    assert [(s["Data Stream"], s["Backing Indices"]) for s in stats.json()] == [(name, 1)]

    # Add then remove a regular index as backing index
    # Not matching the data stream template, which only allows data streams
    extra = f"extra-{unique}"
    mappings = {"mappings": {"properties": {"@timestamp": {"type": "date"}}}}
    assert run_esctl("raw", "-X", "PUT", f"/{extra}", "-d", json.dumps(mappings)).code == 0
    for action in ("add_backing_index", "remove_backing_index"):
        modify = run_esctl(
            "data-stream", "modify", "--body", body_file({"actions": [{action: {"data_stream": name, "index": extra}}]})
        )
        if distribution == "opensearch" and server_version < (3, 8):
            assert modify.code == 1
            assert "This command needs Elasticsearch or OpenSearch 3.8+" in modify.err
        else:
            assert modify.code == 0, modify.err
            assert modify.json() == {"acknowledged": True}

    assert run_esctl("data-stream", "delete", name).code == 0
    assert name not in [d["Name"] for d in run_esctl("data-stream", "list", "-f", "json").json()]


@pytest.mark.usefixtures("data_stream_template")
def test_data_stream_lifecycle_commands_need_elasticsearch(run_esctl, unique, distribution):
    name = f"{unique}-app"
    assert run_esctl("data-stream", "create", name).code == 0

    set_ = run_esctl("data-stream", "lifecycle", "set", name, "--data-retention", "7d")
    get = run_esctl("data-stream", "lifecycle", "get", name, "-f", "json")
    explain = run_esctl("data-stream", "lifecycle", "explain", name, "-f", "json")
    delete = run_esctl("data-stream", "lifecycle", "delete", name)

    if distribution == "opensearch":
        for result in (set_, get, explain, delete):
            assert result.code == 1
            assert ES_ONLY in result.err
    else:
        assert set_.code == 0, set_.err
        assert get.json()[name]["data_retention"] == "7d"
        assert all(index.startswith(".ds-") for index in explain.json())
        assert delete.json() == {"acknowledged": True}


def test_data_stream_migrate(run_esctl, templates, unique, distribution):
    alias = f"{unique}-logs"
    index = {"aliases": {alias: {"is_write_index": True}}, "mappings": {"properties": {"@timestamp": {"type": "date"}}}}
    # Before the template: it only allows data streams
    assert run_esctl("raw", "-X", "PUT", f"/{unique}-logs-000001", "-d", json.dumps(index)).code == 0
    templates.create()

    result = run_esctl("data-stream", "migrate", alias)

    if distribution == "opensearch":
        assert result.code == 1
        assert ES_ONLY in result.err
    else:
        assert result.code == 0, result.err
        assert [d["Name"] for d in run_esctl("data-stream", "list", alias, "-f", "json").json()] == [alias]


# Elasticsearch deprecates legacy templates
@pytest.mark.filterwarnings("ignore:Legacy index templates are deprecated")
def test_legacy_templates(run_esctl, unique, body_file):
    name = f"{unique}-legacy"
    body = {"index_patterns": [f"{unique}-legacy-*"], "order": 3, "settings": {"number_of_shards": 1}}

    assert run_esctl("template", "legacy", "set", name, "--body", body_file(body)).code == 0
    try:
        refused = run_esctl("template", "legacy", "set", name, "--create", "--body", body_file(body))
        assert refused.code == 1

        templates = run_esctl("template", "legacy", "get", name, "-f", "json")
        assert templates.code == 0, templates.err
        assert templates.json()[name]["order"] == 3
        assert templates.json()[name]["index_patterns"] == [f"{unique}-legacy-*"]
    finally:
        assert run_esctl("template", "legacy", "delete", name).code == 0

    assert run_esctl("template", "legacy", "get", name).code == 1


def test_dangling_list(run_esctl):
    result = run_esctl("dangling", "list", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == []
