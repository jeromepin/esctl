"""Index and alias commands against a real Elasticsearch or OpenSearch."""

import json

import pytest

MAPPING = {"properties": {"msg": {"type": "text"}, "level": {"type": "keyword"}}}


@pytest.fixture
def delete_after(run_esctl):
    """Delete the indices registered by the test, by name: Elasticsearch refuses wildcard deletes."""
    names: list[str] = []
    yield names.append
    if names:
        run_esctl("raw", "-X", "DELETE", f"/{','.join(names)}?ignore_unavailable=true")


@pytest.fixture
def body(tmp_path):
    def write(content):
        path = tmp_path / f"body-{len(list(tmp_path.iterdir()))}.json"
        path.write_text(json.dumps(content))
        return str(path)

    return write


def create(run_esctl, name, settings=None, aliases=None):
    content = {"settings": settings or {"number_of_shards": 1, "number_of_replicas": 0}, "aliases": aliases or {}}
    result = run_esctl("raw", "-X", "PUT", f"/{name}", "-d", json.dumps(content))
    assert result.code == 0, result.err


def index_document(run_esctl, name, document):
    result = run_esctl("raw", "-X", "POST", f"/{name}/_doc?refresh=true", "-d", json.dumps(document))
    assert result.code == 0, result.err


def ok(result):
    assert result.code == 0, result.err
    return result


def test_mapping_round_trip(run_esctl, index_name, body):
    create(run_esctl, index_name)

    ok(run_esctl("index", "mapping", "set", index_name, "--body", body(MAPPING)))

    mapping = ok(
        run_esctl("index", "mapping", "get", index_name, "--jmespath", f'"{index_name}".mappings', "-f", "json")
    ).json()
    assert mapping == {"Result": MAPPING}
    field = ok(run_esctl("index", "mapping", "field", index_name, "level", "-f", "json", "--no-pretty")).json()
    assert field[index_name]["mappings"]["level"]["mapping"] == {"level": {"type": "keyword"}}


@pytest.mark.parametrize(
    "argv",
    [
        # Actions print the JSON response, the others display it in the selected format
        ("index", "refresh"),
        ("index", "flush"),
        ("index", "forcemerge"),
        ("index", "clear-cache"),
        ("index", "show", "-f", "json"),
        ("index", "stats", "-f", "json"),
        ("index", "segments", "-f", "json"),
        ("index", "recovery", "-f", "json"),
        ("index", "shard-stores", "-f", "json"),
        ("index", "resolve", "-f", "json"),
    ],
    ids=lambda argv: " ".join(argv[:2]),
)
def test_index_commands_on_an_index(run_esctl, index_name, argv):
    create(run_esctl, index_name)
    index_document(run_esctl, index_name, {"msg": "hello"})

    result = ok(run_esctl(*argv[:2], index_name, *argv[2:]))

    assert result.json()


def test_forcemerge_to_one_segment(run_esctl, index_name):
    create(run_esctl, index_name)
    for i in range(3):
        index_document(run_esctl, index_name, {"msg": f"hello {i}"})

    ok(run_esctl("index", "forcemerge", index_name, "--max-num-segments", "1"))
    # OpenSearch only searches the merged segment after a refresh
    ok(run_esctl("index", "refresh", index_name))

    segments = ok(run_esctl("index", "segments", index_name, "-f", "json", "--no-pretty")).json()
    assert segments["indices"][index_name]["shards"]["0"][0]["num_search_segments"] == 1


def test_block_then_shrink_split_and_clone(run_esctl, index_name, body, delete_after):
    small, big, copy = f"{index_name}-small", f"{index_name}-big", f"{index_name}-copy"
    for name in (index_name, small, big, copy):
        delete_after(name)
    create(run_esctl, index_name, settings={"number_of_shards": 2, "number_of_replicas": 0})
    index_document(run_esctl, index_name, {"msg": "hello"})

    # Resizing requires a read-only source index
    ok(run_esctl("index", "block", index_name, "write"))
    no_replica = {"settings": {"index.number_of_replicas": 0, "index.blocks.write": None}}
    ok(
        run_esctl(
            "index",
            "shrink",
            index_name,
            small,
            "--body",
            body({**no_replica, "settings": {**no_replica["settings"], "index.number_of_shards": 1}}),
        )
    )
    ok(
        run_esctl(
            "index",
            "split",
            index_name,
            big,
            "--body",
            body({"settings": {**no_replica["settings"], "index.number_of_shards": 4}}),
        )
    )
    ok(run_esctl("index", "clone", index_name, copy, "--body", body(no_replica)))

    shards = {
        row["Index"]: row["Primary"] for row in ok(run_esctl("index", "list", f"{index_name}*", "-f", "json")).json()
    }
    assert shards == {index_name: "2", small: "1", big: "4", copy: "2"}
    ok(run_esctl("raw", "-X", "POST", f"/{small},{big},{copy}/_refresh"))
    for name in (small, big, copy):
        assert ok(run_esctl("raw", f"/{name}/_count")).json()["count"] == 1


def test_write_block_rejects_writes(run_esctl, index_name):
    create(run_esctl, index_name)

    ok(run_esctl("index", "block", index_name, "write"))

    assert run_esctl("raw", "-X", "POST", f"/{index_name}/_doc", "-d", '{"msg": "refused"}').code == 1
    ok(run_esctl("index", "settings", "set", index_name, "blocks.write", "false"))


def test_rollover_through_an_alias(run_esctl, index_name, body, delete_after):
    first, second, alias = f"{index_name}-000001", f"{index_name}-000002", f"{index_name}-write"
    delete_after(first)
    delete_after(second)
    create(run_esctl, first, aliases={alias: {"is_write_index": True}})
    index_document(run_esctl, alias, {"msg": "hello"})

    dry_run = ok(
        run_esctl("index", "rollover", alias, "--dry-run", "--body", body({"conditions": {"max_docs": 1}}))
    ).json()
    assert dry_run["dry_run"] is True
    assert dry_run["rolled_over"] is False
    assert dry_run["new_index"] == second

    rolled = ok(run_esctl("index", "rollover", alias)).json()
    assert rolled["rolled_over"] is True
    assert rolled["new_index"] == second
    aliases = ok(run_esctl("raw", f"/_alias/{alias}")).json()
    assert aliases[second]["aliases"][alias]["is_write_index"] is True


def test_alias_add_update_and_delete(run_esctl, index_name, body, delete_after):
    other, alias, errors = f"{index_name}-other", f"{index_name}-current", f"{index_name}-errors"
    delete_after(other)
    create(run_esctl, index_name)
    create(run_esctl, other)

    ok(run_esctl("alias", "add", index_name, alias))
    ok(run_esctl("alias", "add", index_name, errors, "--body", body({"filter": {"term": {"level": "error"}}})))
    assert [row["Index"] for row in ok(run_esctl("alias", "list", alias, "-f", "json")).json()] == [index_name]
    filtered = ok(run_esctl("raw", f"/{index_name}/_alias/{errors}")).json()
    assert filtered[index_name]["aliases"][errors]["filter"] == {"term": {"level": "error"}}

    actions = {
        "actions": [{"remove": {"index": index_name, "alias": alias}}, {"add": {"index": other, "alias": alias}}]
    }
    ok(run_esctl("alias", "update", "--body", body(actions)))
    assert [row["Index"] for row in ok(run_esctl("alias", "list", alias, "-f", "json")).json()] == [other]

    ok(run_esctl("alias", "delete", other, alias))
    ok(run_esctl("alias", "delete", index_name, errors))
    assert ok(run_esctl("alias", "list", f"{index_name}*", "-f", "json")).json() == []


def test_analyze(run_esctl, index_name, body):
    tokens = ok(run_esctl("index", "analyze", "Hello World", "--analyzer", "standard", "-f", "json")).json()
    assert [token["Token"] for token in tokens] == ["hello", "world"]

    create(run_esctl, index_name)
    ok(run_esctl("index", "mapping", "set", index_name, "--body", body(MAPPING)))
    keyword = ok(
        run_esctl(
            "index",
            "analyze",
            "--index",
            index_name,
            "--body",
            body({"field": "level", "text": "Big Error"}),
            "-f",
            "json",
        )
    ).json()
    assert [token["Token"] for token in keyword] == ["Big Error"]


def test_validate_query(run_esctl, index_name, body):
    create(run_esctl, index_name)

    valid = ok(
        run_esctl("index", "validate-query", index_name, "--body", body({"query": {"match_all": {}}}), "-f", "json")
    )
    assert valid.json()["Valid"] is True
    invalid = ok(run_esctl("index", "validate-query", index_name, "--query-string", "msg:(", "--explain", "-f", "json"))
    assert invalid.json()["Valid"] is False


@pytest.mark.parametrize("argv", [("index", "disk-usage"), ("index", "field-usage")], ids=" ".join)
def test_elasticsearch_only_commands(run_esctl, index_name, distribution, argv):
    create(run_esctl, index_name)
    index_document(run_esctl, index_name, {"msg": "hello"})

    result = run_esctl(*argv, index_name, "-f", "json")

    if distribution == "opensearch":
        assert result.code == 1
        assert "This command needs Elasticsearch" in result.err
    else:
        assert result.code == 0, result.err
        assert result.json()
