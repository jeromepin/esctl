def test_snapshot_round_trip(run_esctl, index_name, body_file):
    # Relative to `path.repo`, set on the server
    repository = f"{index_name}-repository"
    repository_body = body_file({"type": "fs", "settings": {"location": repository}}, "repository.json")
    assert run_esctl("repository", "create", repository, "--body", repository_body).code == 0

    try:
        assert run_esctl("raw", "-X", "PUT", f"/{index_name}/_doc/1?refresh=true", "-d", '{"msg": "hello"}').code == 0

        snapshot_body = body_file({"indices": index_name, "include_global_state": False}, "snapshot.json")
        created = run_esctl("snapshot", "create", repository, "snap-1", "--wait", "--body", snapshot_body)
        assert created.code == 0, created.err
        assert created.json()["snapshot"]["state"] == "SUCCESS"

        shown = run_esctl("snapshot", "show", repository, "snap-1", "-f", "json")
        assert shown.code == 0, shown.err
        assert (shown.json()["State"], shown.json()["Indices"]) == ("SUCCESS", [index_name])

        status = run_esctl("snapshot", "status", repository, "snap-1", "-f", "json")
        assert status.code == 0, status.err
        assert [(s["Snapshot"], s["State"], s["Shards Failed"]) for s in status.json()] == [("snap-1", "SUCCESS", 0)]

        cloned = run_esctl("snapshot", "clone", repository, "snap-1", "snap-2", "--indices", index_name)
        assert cloned.code == 0, cloned.err
        listed = run_esctl("snapshot", "list", repository, "-f", "json")
        assert sorted(s["ID"] for s in listed.json()) == ["snap-1", "snap-2"]

        # Restored next to the original index: `<index>-copy`, deleted by the index_name fixture
        restore_body = body_file(
            {"indices": index_name, "rename_pattern": "(.+)", "rename_replacement": "$1-copy"}, "restore.json"
        )
        restored = run_esctl("snapshot", "restore", repository, "snap-1", "--wait", "--body", restore_body)
        assert restored.code == 0, restored.err
        assert run_esctl("raw", "-X", "POST", f"/{index_name}-copy/_refresh").code == 0
        assert run_esctl("raw", f"/{index_name}-copy/_count").json()["count"] == 1

        deleted = run_esctl("snapshot", "delete", repository, "snap-1,snap-2")
        assert deleted.code == 0, deleted.err
        assert run_esctl("snapshot", "list", repository, "-f", "json").json() == []

        cleaned = run_esctl("repository", "cleanup", repository)
        assert cleaned.code == 0, cleaned.err
        assert "deleted_blobs" in cleaned.json()["results"]
    finally:
        run_esctl("snapshot", "delete", repository, "snap-1,snap-2")
        assert run_esctl("repository", "delete", repository).code == 0

    assert repository not in run_esctl("repository", "list").out


def test_pipeline_round_trip(run_esctl, index_name, body_file):
    pipeline = f"{index_name}-pipeline"
    definition = {"description": "Add a field", "processors": [{"set": {"field": "env", "value": "prod"}}]}
    assert run_esctl("pipeline", "set", pipeline, "--body", body_file(definition)).code == 0

    try:
        got = run_esctl("pipeline", "get", pipeline, "-f", "json")
        assert got.code == 0, got.err
        assert got.json()[pipeline]["processors"] == definition["processors"]

        docs = {"docs": [{"_source": {"message": "hello"}}]}
        simulated = run_esctl("pipeline", "simulate", pipeline, "--body", body_file(docs, "docs.json"))
        assert simulated.code == 0, simulated.err
        assert simulated.json()["docs"][0]["doc"]["_source"] == {"message": "hello", "env": "prod"}

        verbose = run_esctl(
            "pipeline", "simulate", pipeline, "--each-processor", "--body", body_file(docs, "docs.json")
        )
        assert verbose.code == 0, verbose.err
        assert verbose.json()["docs"][0]["processor_results"][0]["doc"]["_source"]["env"] == "prod"

        inline = run_esctl("pipeline", "simulate", "--body", body_file({**docs, "pipeline": definition}, "inline.json"))
        assert inline.code == 0, inline.err
        assert inline.json()["docs"][0]["doc"]["_source"]["env"] == "prod"
    finally:
        assert run_esctl("pipeline", "delete", pipeline).code == 0

    assert run_esctl("pipeline", "get", pipeline).code != 0


def test_pipeline_grok_patterns(run_esctl):
    result = run_esctl("pipeline", "grok-patterns", "-f", "json")

    assert result.code == 0, result.err
    assert "WORD" in [pattern["Name"] for pattern in result.json()]


def test_script_round_trip(run_esctl, index_name, body_file):
    script = f"{index_name}-script"
    body = body_file({"script": {"lang": "painless", "source": "params.a + params.b"}})
    assert run_esctl("script", "set", script, "--script-context", "score", "--body", body).code == 0

    try:
        got = run_esctl("script", "get", script, "--jmespath", "script.source", "-f", "json")
        assert got.code == 0, got.err
        assert got.json() == {"Result": "params.a + params.b"}
    finally:
        assert run_esctl("script", "delete", script).code == 0

    # A missing script is a 404
    assert run_esctl("script", "get", script).code != 0


def test_script_contexts_and_languages(run_esctl):
    contexts = run_esctl("script", "contexts", "-f", "json")
    assert contexts.code == 0, contexts.err
    assert "score" in [context["Name"] for context in contexts.json()]

    languages = run_esctl("script", "languages", "-f", "json")
    assert languages.code == 0, languages.err
    assert "painless" in [language["Language"] for language in languages.json()]


def test_script_painless_execute(run_esctl, body_file):
    body = body_file({"script": {"source": "params.a + params.b", "params": {"a": 1, "b": 2}}})

    result = run_esctl("script", "painless-execute", "--body", body)

    assert result.code == 0, result.err
    assert result.json() == {"result": "3"}
