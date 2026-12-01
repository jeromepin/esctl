"""The index administration commands: each one sends the expected request."""

import io

import pytest

ACK = {"acknowledged": True}


@pytest.mark.parametrize(
    ("argv", "method", "path", "query"),
    [
        (("index", "show", "logs"), "GET", "/logs", {}),
        (("index", "show", "logs", "--include-defaults"), "GET", "/logs", {"include_defaults": ["true"]}),
        (("index", "stats"), "GET", "/_stats", {}),
        (("index", "stats", "logs", "--metric", "docs,store"), "GET", "/logs/_stats/docs,store", {}),
        (("index", "mapping", "get", "logs"), "GET", "/logs/_mapping", {}),
        (("index", "mapping", "field", "logs", "msg,user.*"), "GET", "/logs/_mapping/field/msg,user.*", {}),
        (("index", "segments"), "GET", "/_segments", {}),
        (("index", "segments", "logs"), "GET", "/logs/_segments", {}),
        (("index", "recovery", "logs", "--active-only"), "GET", "/logs/_recovery", {"active_only": ["true"]}),
        (("index", "shard-stores", "logs", "--status", "all"), "GET", "/logs/_shard_stores", {"status": ["all"]}),
        (("index", "resolve", "logs*"), "GET", "/_resolve/index/logs*", {}),
    ],
    ids=lambda value: " ".join(value) if isinstance(value, tuple) else None,
)
def test_read_commands(run_esctl, fake_es, argv, method, path, query):
    fake_es.on(method, path, {"logs": {"a": 1}})

    result = run_esctl(*argv, "-f", "json")

    assert result.code == 0, result.err
    assert fake_es.last(method, path).query == query
    assert result.json()


def test_responses_keyed_by_index_keep_the_index_names(run_esctl, fake_es):
    fake_es.on("GET", "/logs_2024/_mapping", {"logs_2024": {"mappings": {"properties": {"msg": {"type": "text"}}}}})

    result = run_esctl(
        "index", "mapping", "get", "logs_2024", "-f", "value", "-c", "logs_2024 Mappings Properties Msg Type"
    )

    assert result.code == 0, result.err
    assert result.out == "text\n"


@pytest.mark.parametrize(
    ("argv", "method", "path", "query"),
    [
        (("index", "refresh", "logs"), "POST", "/logs/_refresh", {}),
        (("index", "flush", "logs"), "POST", "/logs/_flush", {}),
        (("index", "forcemerge", "logs"), "POST", "/logs/_forcemerge", {}),
        (
            ("index", "forcemerge", "logs", "--max-num-segments", "1", "--only-expunge-deletes"),
            "POST",
            "/logs/_forcemerge",
            {"max_num_segments": ["1"], "only_expunge_deletes": ["true"]},
        ),
        (("index", "clear-cache", "logs"), "POST", "/logs/_cache/clear", {}),
        (
            ("index", "clear-cache", "logs", "--fielddata", "--query", "--request"),
            "POST",
            "/logs/_cache/clear",
            {"fielddata": ["true"], "query": ["true"], "request": ["true"]},
        ),
        (("index", "block", "logs", "write"), "PUT", "/logs/_block/write", {}),
        (("index", "rollover", "logs-write"), "POST", "/logs-write/_rollover", {}),
        (
            ("index", "rollover", "logs-write", "logs-2", "--dry-run"),
            "POST",
            "/logs-write/_rollover/logs-2",
            {"dry_run": ["true"]},
        ),
        (("index", "shrink", "logs", "small"), "PUT", "/logs/_shrink/small", {}),
        (("index", "split", "logs", "big"), "PUT", "/logs/_split/big", {}),
        (("index", "clone", "logs", "copy"), "PUT", "/logs/_clone/copy", {}),
    ],
    ids=lambda value: " ".join(value) if isinstance(value, tuple) else None,
)
def test_action_commands_without_body(run_esctl, fake_es, argv, method, path, query):
    fake_es.on(method, path, ACK)

    result = run_esctl(*argv)

    assert result.code == 0, result.err
    request = fake_es.last(method, path)
    assert request.query == query
    assert request.body is None
    assert result.json() == ACK


@pytest.mark.parametrize(
    ("argv", "method", "path", "body"),
    [
        (("index", "mapping", "set", "logs"), "PUT", "/logs/_mapping", {"properties": {"msg": {"type": "text"}}}),
        (("index", "rollover", "logs-write"), "POST", "/logs-write/_rollover", {"conditions": {"max_docs": 1}}),
        (
            ("index", "shrink", "logs", "small"),
            "PUT",
            "/logs/_shrink/small",
            {"settings": {"index.number_of_shards": 1}},
        ),
        (("index", "split", "logs", "big"), "PUT", "/logs/_split/big", {"settings": {"index.number_of_shards": 4}}),
        (("index", "clone", "logs", "copy"), "PUT", "/logs/_clone/copy", {"settings": {"index.number_of_replicas": 0}}),
    ],
    ids=lambda value: " ".join(value) if isinstance(value, tuple) else None,
)
def test_action_commands_send_their_body(run_esctl, fake_es, body_file, argv, method, path, body):
    fake_es.on(method, path, ACK)

    result = run_esctl(*argv, "--body", body_file(body))

    assert result.code == 0, result.err
    assert fake_es.last(method, path).body == body


def test_required_bodies_are_read_from_stdin(run_esctl, fake_es, monkeypatch):
    fake_es.on("PUT", "/logs/_mapping", ACK)
    monkeypatch.setattr("sys.stdin", io.StringIO('{"properties": {}}'))

    result = run_esctl("index", "mapping", "set", "logs")

    assert result.code == 0, result.err
    assert fake_es.last("PUT", "/logs/_mapping").body == {"properties": {}}


def test_analyze_shows_the_tokens_of_a_text(run_esctl, fake_es):
    tokens = {"tokens": [{"token": "hello", "start_offset": 0, "end_offset": 5, "type": "<ALPHANUM>", "position": 0}]}
    fake_es.on("POST", "/_analyze", tokens)

    result = run_esctl("index", "analyze", "Hello", "--analyzer", "standard", "-f", "json")

    assert result.code == 0, result.err
    assert fake_es.last("POST", "/_analyze").body == {"text": "Hello", "analyzer": "standard"}
    assert result.json() == [{"Token": "hello", "Start": 0, "End": 5, "Type": "<ALPHANUM>", "Position": 0}]


def test_analyze_with_a_body_and_an_index(run_esctl, fake_es, body_file):
    fake_es.on("POST", "/logs/_analyze", {"tokens": []})

    result = run_esctl("index", "analyze", "--index", "logs", "--body", body_file({"field": "msg", "text": "a b"}))

    assert result.code == 0, result.err
    assert fake_es.last("POST", "/logs/_analyze").body == {"field": "msg", "text": "a b"}


def test_analyze_refuses_explanations(run_esctl, fake_es, body_file):
    fake_es.on("POST", "/_analyze", {"detail": {}})

    result = run_esctl("index", "analyze", "--body", body_file({"text": "a", "explain": True}))

    assert result.code == 1
    assert "Only the tokens can be displayed" in result.err


def test_validate_query_with_a_query_string(run_esctl, fake_es):
    fake_es.on("POST", "/logs/_validate/query", {"valid": True})

    result = run_esctl("index", "validate-query", "logs", "--query-string", "user:bob", "--explain", "-f", "json")

    assert result.code == 0, result.err
    request = fake_es.last("POST", "/logs/_validate/query")
    assert request.query == {"q": ["user:bob"], "explain": ["true"]}
    assert request.body is None
    assert result.json() == {"Valid": True}


def test_validate_query_with_a_body(run_esctl, fake_es, body_file):
    fake_es.on("POST", "/_validate/query", {"valid": False})

    result = run_esctl("index", "validate-query", "--body", body_file({"query": {"match_all": {}}}))

    assert result.code == 0, result.err
    assert fake_es.last("POST", "/_validate/query").body == {"query": {"match_all": {}}}


@pytest.mark.parametrize(
    ("argv", "method", "path", "query"),
    [
        (("index", "disk-usage", "logs"), "POST", "/logs/_disk_usage", {"run_expensive_tasks": ["true"]}),
        (("index", "field-usage", "logs", "--fields", "msg"), "GET", "/logs/_field_usage_stats", {"fields": ["msg"]}),
    ],
    ids=lambda value: " ".join(value) if isinstance(value, tuple) else None,
)
def test_elasticsearch_only_commands(run_esctl, fake_es, argv, method, path, query):
    fake_es.on(method, path, {"_shards": {"total": 1}, "logs": {"fields": {}}})

    result = run_esctl(*argv, "-f", "json")

    assert result.code == 0, result.err
    assert fake_es.last(method, path).query == query


@pytest.mark.parametrize(
    ("argv", "method", "path"),
    [
        (("index", "disk-usage", "logs"), "POST", "/logs/_disk_usage"),
        (("index", "field-usage", "logs"), "GET", "/logs/_field_usage_stats"),
    ],
)
def test_elasticsearch_only_commands_explain_why_they_fail_on_opensearch(run_esctl, fake_es, argv, method, path):
    fake_es.opensearch = True
    fake_es.on(
        method, path, {"error": f"no handler found for uri [{path}] and method [{method}]", "status": 400}, status=400
    )

    result = run_esctl(*argv)

    assert result.code == 1
    assert "This command needs Elasticsearch" in result.err


def test_invalid_bodies_are_reported(run_esctl, fake_es, tmp_path):
    path = tmp_path / "body.json"
    path.write_text("{oops")

    result = run_esctl("index", "mapping", "set", "logs", "--body", str(path))

    assert result.code == 1
    assert "The request body is not valid JSON" in result.err
    assert fake_es.requests == []
