import pytest

TEMPLATE = {"index_patterns": ["logs-*"], "composed_of": ["base"], "priority": 100}
COMPONENT = {"template": {"settings": {"number_of_shards": 1}}}


@pytest.mark.parametrize(
    ("argv", "path", "response", "expected"),
    [
        (
            ("template", "index", "get"),
            "/_index_template",
            {"index_templates": [{"name": "logs", "index_template": TEMPLATE}]},
            {"logs": TEMPLATE},
        ),
        (
            ("template", "index", "get", "logs"),
            "/_index_template/logs",
            {"index_templates": [{"name": "logs", "index_template": TEMPLATE}]},
            {"logs": TEMPLATE},
        ),
        (
            ("template", "component", "get", "base"),
            "/_component_template/base",
            {"component_templates": [{"name": "base", "component_template": COMPONENT}]},
            {"base": COMPONENT},
        ),
        (("template", "legacy", "get"), "/_template", {"old": {"order": 0}}, {"old": {"order": 0}}),
        (("template", "legacy", "get", "old"), "/_template/old", {"old": {"order": 0}}, {"old": {"order": 0}}),
    ],
)
def test_template_get_shows_templates_keyed_by_name(run_esctl, fake_es, argv, path, response, expected):
    fake_es.on("GET", path, response)

    result = run_esctl(*argv, "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == expected


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ((), "| logs.app_v1 Index Patterns | ['logs-*'] |"),
        (("--no-pretty",), "| logs.app_v1.index_patterns | ['logs-*'] |"),
    ],
)
def test_template_get_keeps_template_names_in_tables(run_esctl, fake_es, options, expected):
    templates = {"index_templates": [{"name": "logs.app_v1", "index_template": {"index_patterns": ["logs-*"]}}]}
    fake_es.on("GET", "/_index_template", templates)

    result = run_esctl("template", "index", "get", *options)

    assert result.code == 0, result.err
    assert expected in result.out


@pytest.mark.parametrize(
    ("kind", "path", "body"),
    [
        ("index", "/_index_template/logs", TEMPLATE),
        ("component", "/_component_template/logs", COMPONENT),
        ("legacy", "/_template/logs", {"index_patterns": ["old-*"], "order": 1}),
    ],
)
def test_template_set_sends_the_body(run_esctl, fake_es, body_file, kind, path, body):
    fake_es.on("PUT", path, {"acknowledged": True})

    result = run_esctl("template", kind, "set", "logs", "--body", body_file(body))

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True}
    request = fake_es.last("PUT", path)
    assert request.body == body
    assert request.query == {}


@pytest.mark.parametrize(
    ("kind", "path"),
    [("index", "/_index_template/logs"), ("component", "/_component_template/logs"), ("legacy", "/_template/logs")],
)
def test_template_set_can_refuse_to_replace(run_esctl, fake_es, body_file, kind, path):
    fake_es.on("PUT", path, {"acknowledged": True})

    result = run_esctl("template", kind, "set", "logs", "--create", "--body", body_file({}))

    assert result.code == 0, result.err
    assert fake_es.last("PUT", path).query == {"create": ["true"]}


@pytest.mark.parametrize(
    ("kind", "path"),
    [("index", "/_index_template/logs"), ("component", "/_component_template/logs"), ("legacy", "/_template/logs")],
)
def test_template_delete(run_esctl, fake_es, kind, path):
    fake_es.on("DELETE", path, {"acknowledged": True})

    result = run_esctl("template", kind, "delete", "logs")

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True}


def test_template_index_simulate_an_existing_template(run_esctl, fake_es):
    fake_es.on(
        "POST", "/_index_template/_simulate/logs", {"template": {"settings": {"index": {"number_of_shards": "1"}}}}
    )

    result = run_esctl(
        "template", "index", "simulate", "logs", "--jmespath", "template.settings.index.number_of_shards"
    )

    assert result.code == 0, result.err
    assert "1" in result.out
    assert fake_es.last("POST", "/_index_template/_simulate/logs").body is None


def test_template_index_simulate_a_template_body(run_esctl, fake_es, body_file):
    fake_es.on("POST", "/_index_template/_simulate", {"template": {}, "overlapping": []})

    result = run_esctl("template", "index", "simulate", "--body", body_file(TEMPLATE), "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == {"Template": {}, "Overlapping": []}
    assert fake_es.last("POST", "/_index_template/_simulate").body == TEMPLATE


def test_template_index_simulate_needs_a_name_or_a_body(run_esctl, fake_es):
    result = run_esctl("template", "index", "simulate")

    assert result.code == 1
    assert "Give the name of an index template, or the template to simulate with --body" in result.err
    assert fake_es.requests == []
