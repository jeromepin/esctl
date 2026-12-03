import pytest

SCRIPT = {"script": {"lang": "painless", "source": "params.a + params.b"}}


def test_script_get(run_esctl, fake_es):
    fake_es.on("GET", "/_scripts/sum", {"_id": "sum", "found": True, **SCRIPT})

    result = run_esctl("script", "get", "sum", "-f", "value", "-c", "Script Source")

    assert result.code == 0, result.err
    assert result.out == "params.a + params.b\n"


@pytest.mark.parametrize(
    ("argv", "path"), [((), "/_scripts/sum"), (("--script-context", "score"), "/_scripts/sum/score")]
)
def test_script_set(run_esctl, fake_es, body_file, argv, path):
    fake_es.on("PUT", path, {"acknowledged": True})

    result = run_esctl("script", "set", "sum", *argv, "--body", body_file(SCRIPT))

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True}
    assert fake_es.last("PUT", path).body == SCRIPT


def test_script_delete(run_esctl, fake_es):
    fake_es.on("DELETE", "/_scripts/sum", {"acknowledged": True})

    result = run_esctl("script", "delete", "sum")

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True}


def test_script_contexts(run_esctl, fake_es):
    contexts = {
        "contexts": [
            {"name": "score", "methods": [{"name": "execute", "return_type": "double"}, {"name": "getParams"}]},
            {"name": "update", "methods": []},
        ]
    }
    fake_es.on("GET", "/_script_context", contexts)

    result = run_esctl("script", "contexts", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [{"Name": "score", "Methods": "execute, getParams"}, {"Name": "update", "Methods": ""}]


def test_script_languages(run_esctl, fake_es):
    languages = {
        "types_allowed": ["stored", "inline"],
        "language_contexts": [{"language": "painless", "contexts": ["score", "update"]}],
    }
    fake_es.on("GET", "/_script_language", languages)

    result = run_esctl("script", "languages", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [{"Language": "painless", "Types Allowed": "inline, stored", "Contexts": "score, update"}]


def test_script_painless_execute(run_esctl, fake_es, body_file):
    fake_es.on("POST", "/_scripts/painless/_execute", {"result": "3"})
    body = {"script": {"source": "params.a + params.b", "params": {"a": 1, "b": 2}}}

    result = run_esctl("script", "painless-execute", "--body", body_file(body))

    assert result.code == 0, result.err
    assert result.json() == {"result": "3"}
    assert fake_es.last("POST", "/_scripts/painless/_execute").body == body
