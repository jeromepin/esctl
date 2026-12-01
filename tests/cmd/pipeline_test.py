import pytest

PIPELINE = {"description": "Add a field", "processors": [{"set": {"field": "env", "value": "prod"}}]}


@pytest.mark.parametrize(("argv", "path"), [((), "/_ingest/pipeline"), (("add-env",), "/_ingest/pipeline/add-env")])
def test_pipeline_get(run_esctl, fake_es, argv, path):
    fake_es.on("GET", path, {"add-env": PIPELINE})

    result = run_esctl("pipeline", "get", *argv, "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == {"add-env": PIPELINE}


def test_pipeline_get_keeps_pipeline_ids_in_tables(run_esctl, fake_es):
    fake_es.on("GET", "/_ingest/pipeline/my_pipeline", {"my_pipeline": {"description": "d"}})

    result = run_esctl("pipeline", "get", "my_pipeline", "-f", "value", "-c", "my_pipeline Description")

    assert result.code == 0, result.err
    assert result.out == "d\n"


def test_pipeline_set(run_esctl, fake_es, body_file):
    fake_es.on("PUT", "/_ingest/pipeline/add-env", {"acknowledged": True})

    result = run_esctl("pipeline", "set", "add-env", "--body", body_file(PIPELINE))

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True}
    assert fake_es.last("PUT", "/_ingest/pipeline/add-env").body == PIPELINE


def test_pipeline_delete(run_esctl, fake_es):
    fake_es.on("DELETE", "/_ingest/pipeline/add-env", {"acknowledged": True})

    result = run_esctl("pipeline", "delete", "add-env")

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True}


SIMULATION = {"docs": [{"doc": {"_source": {"env": "prod"}}}]}
DOCS = {"docs": [{"_source": {"message": "hello"}}]}


def test_pipeline_simulate_an_existing_pipeline(run_esctl, fake_es, body_file):
    fake_es.on("POST", "/_ingest/pipeline/add-env/_simulate", SIMULATION)

    result = run_esctl("pipeline", "simulate", "add-env", "--each-processor", "--body", body_file(DOCS))

    assert result.code == 0, result.err
    assert result.json() == SIMULATION
    request = fake_es.last("POST", "/_ingest/pipeline/add-env/_simulate")
    assert request.query == {"verbose": ["true"]}
    assert request.body == DOCS


def test_pipeline_simulate_the_pipeline_of_the_body(run_esctl, fake_es, body_file):
    fake_es.on("POST", "/_ingest/pipeline/_simulate", SIMULATION)
    body = {**DOCS, "pipeline": PIPELINE}

    result = run_esctl("pipeline", "simulate", "--body", body_file(body))

    assert result.code == 0, result.err
    request = fake_es.last("POST", "/_ingest/pipeline/_simulate")
    assert request.query == {}
    assert request.body == body


def test_pipeline_grok_patterns(run_esctl, fake_es):
    fake_es.on("GET", "/_ingest/processor/grok", {"patterns": {"WORD": "\\b\\w+\\b", "INT": "[+-]?\\d+"}})

    result = run_esctl("pipeline", "grok-patterns", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [{"Name": "INT", "Pattern": "[+-]?\\d+"}, {"Name": "WORD", "Pattern": "\\b\\w+\\b"}]
