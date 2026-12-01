import pytest

DATA_STREAM = {
    "name": "logs-app",
    "timestamp_field": {"name": "@timestamp"},
    "indices": [{"index_name": ".ds-logs-app-000001"}, {"index_name": ".ds-logs-app-000002"}],
    "generation": 2,
    "status": "GREEN",
    "template": "logs",
}


@pytest.mark.parametrize(("argv", "path"), [((), "/_data_stream"), (("logs-*",), "/_data_stream/logs-*")])
def test_data_stream_list(run_esctl, fake_es, argv, path):
    fake_es.on("GET", path, {"data_streams": [DATA_STREAM]})

    result = run_esctl("data-stream", "list", *argv, "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [
        {
            "Name": "logs-app",
            "Status": "GREEN",
            "Template": "logs",
            "Generation": 2,
            "Backing Indices": 2,
            "Timestamp Field": "@timestamp",
        }
    ]


@pytest.mark.parametrize(
    ("command", "method", "path"),
    [
        ("create", "PUT", "/_data_stream/logs-app"),
        ("delete", "DELETE", "/_data_stream/logs-app"),
        ("promote", "POST", "/_data_stream/_promote/logs-app"),
        ("migrate", "POST", "/_data_stream/_migrate/logs-app"),
    ],
)
def test_data_stream_actions(run_esctl, fake_es, command, method, path):
    fake_es.on(method, path, {"acknowledged": True})

    result = run_esctl("data-stream", command, "logs-app")

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True}
    assert fake_es.last(method, path).body is None


@pytest.mark.parametrize(("argv", "path"), [((), "/_data_stream/_stats"), (("logs-*",), "/_data_stream/logs-*/_stats")])
def test_data_stream_stats(run_esctl, fake_es, argv, path):
    fake_es.on(
        "GET",
        path,
        {
            "data_stream_count": 1,
            "data_streams": [
                {
                    "data_stream": "logs-app",
                    "backing_indices": 2,
                    "store_size": "1kb",
                    "maximum_timestamp": 1700000000000,
                }
            ],
        },
    )

    result = run_esctl("data-stream", "stats", *argv, "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [
        {"Data Stream": "logs-app", "Backing Indices": 2, "Store Size": "1kb", "Maximum @timestamp": 1700000000000}
    ]
    assert fake_es.last("GET", path).query == {"human": ["true"]}


def test_data_stream_modify(run_esctl, fake_es, body_file):
    body = {"actions": [{"remove_backing_index": {"data_stream": "logs-app", "index": ".ds-logs-app-000001"}}]}
    fake_es.on("POST", "/_data_stream/_modify", {"acknowledged": True})

    result = run_esctl("data-stream", "modify", "--body", body_file(body))

    assert result.code == 0, result.err
    assert fake_es.last("POST", "/_data_stream/_modify").body == body


def test_data_stream_modify_explains_older_opensearch(run_esctl, fake_es, body_file):
    # OpenSearch 2 matches the path with `/_data_stream/{name}`, which has no POST
    fake_es.opensearch = True
    error = "Incorrect HTTP method for uri [/_data_stream/_modify] and method [POST], allowed: [DELETE, PUT, GET]"
    fake_es.on("POST", "/_data_stream/_modify", {"error": error, "status": 405}, status=405)

    result = run_esctl("data-stream", "modify", "--body", body_file({"actions": []}))

    assert result.code == 1
    assert (
        "This command needs Elasticsearch or OpenSearch 3.8+: the server has no /_data_stream/_modify API" in result.err
    )


def test_data_stream_lifecycle_get(run_esctl, fake_es):
    fake_es.on(
        "GET",
        "/_data_stream/logs-app/_lifecycle",
        {"data_streams": [{"name": "logs-app", "lifecycle": {"enabled": True, "data_retention": "7d"}}]},
    )

    result = run_esctl("data-stream", "lifecycle", "get", "logs-app", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == {"logs-app": {"enabled": True, "data_retention": "7d"}}


@pytest.mark.parametrize(
    ("options", "body", "expected"),
    [
        (("--data-retention", "7d"), None, {"data_retention": "7d"}),
        ((), {"data_retention": "30d", "enabled": True}, {"data_retention": "30d", "enabled": True}),
        (("--data-retention", "7d"), {"enabled": True}, {"enabled": True, "data_retention": "7d"}),
    ],
)
def test_data_stream_lifecycle_set(run_esctl, fake_es, body_file, options, body, expected):
    fake_es.on("PUT", "/_data_stream/logs-app/_lifecycle", {"acknowledged": True})
    body_options = ("--body", body_file(body)) if body is not None else ()

    result = run_esctl("data-stream", "lifecycle", "set", "logs-app", *options, *body_options)

    assert result.code == 0, result.err
    assert fake_es.last("PUT", "/_data_stream/logs-app/_lifecycle").body == expected


def test_data_stream_lifecycle_set_needs_a_lifecycle(run_esctl, fake_es):
    result = run_esctl("data-stream", "lifecycle", "set", "logs-app")

    assert result.code == 1
    assert "Give the lifecycle with --data-retention or --body" in result.err
    assert fake_es.requests == []


def test_data_stream_lifecycle_delete(run_esctl, fake_es):
    fake_es.on("DELETE", "/_data_stream/logs-app/_lifecycle", {"acknowledged": True})

    result = run_esctl("data-stream", "lifecycle", "delete", "logs-app")

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True}


def test_data_stream_lifecycle_explain(run_esctl, fake_es):
    index = ".ds-logs-app-000001"
    fake_es.on("GET", "/logs-app/_lifecycle/explain", {"indices": {index: {"managed_by_lifecycle": True}}})

    result = run_esctl("data-stream", "lifecycle", "explain", "logs-app", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == {index: {"managed_by_lifecycle": True}}


@pytest.mark.parametrize(
    ("argv", "method", "path", "api"),
    [
        (("lifecycle", "get", "logs"), "GET", "/_data_stream/logs/_lifecycle", "/_data_stream/{name}/_lifecycle"),
        (
            ("lifecycle", "set", "logs", "--data-retention", "7d"),
            "PUT",
            "/_data_stream/logs/_lifecycle",
            "/_data_stream/{name}/_lifecycle",
        ),
        (("lifecycle", "delete", "logs"), "DELETE", "/_data_stream/logs/_lifecycle", "/_data_stream/{name}/_lifecycle"),
        (("lifecycle", "explain", "logs"), "GET", "/logs/_lifecycle/explain", "/{index}/_lifecycle/explain"),
        (("promote", "logs"), "POST", "/_data_stream/_promote/logs", "/_data_stream/_promote/{name}"),
        (("migrate", "logs"), "POST", "/_data_stream/_migrate/logs", "/_data_stream/_migrate/{name}"),
    ],
)
def test_elasticsearch_only_data_stream_commands_explain_why_they_fail_on_opensearch(
    run_esctl, fake_es, argv, method, path, api
):
    fake_es.opensearch = True
    error = f"no handler found for uri [{path}] and method [{method}]"
    fake_es.on(method, path, {"error": error, "status": 400}, status=400)

    result = run_esctl("data-stream", *argv)

    assert result.code == 1
    assert f"This command needs Elasticsearch: the server has no {api} API" in result.err
