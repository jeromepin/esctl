import pytest

UUID = "zmM4e0JtBkeUjiHD-MihPQ"  # spellchecker:disable-line


def test_dangling_list(run_esctl, fake_es):
    fake_es.on(
        "GET",
        "/_dangling",
        {
            "dangling_indices": [
                {
                    "index_name": "logs",
                    "index_uuid": UUID,
                    "creation_date_millis": 1700000000000,
                    "node_ids": ["n1", "n2"],
                }
            ]
        },
    )

    result = run_esctl("dangling", "list", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == [
        {"Index": "logs", "UUID": UUID, "Creation Date": "2023-11-14T22:13:20+00:00", "Node IDs": "n1, n2"}
    ]


def test_dangling_list_without_dangling_indices(run_esctl, fake_es):
    fake_es.on("GET", "/_dangling", {"dangling_indices": []})

    result = run_esctl("dangling", "list", "-f", "json")

    assert result.code == 0, result.err
    assert result.json() == []


@pytest.mark.parametrize(("command", "method"), [("import", "POST"), ("delete", "DELETE")])
def test_dangling_actions_accept_data_loss(run_esctl, fake_es, command, method):
    fake_es.on(method, f"/_dangling/{UUID}", {"acknowledged": True})

    result = run_esctl("dangling", command, UUID, "--accept-data-loss")

    assert result.code == 0, result.err
    assert result.json() == {"acknowledged": True}
    assert fake_es.last(method, f"/_dangling/{UUID}").query == {"accept_data_loss": ["true"]}


@pytest.mark.parametrize("command", ["import", "delete"])
def test_dangling_actions_require_accepting_data_loss(run_esctl, fake_es, command):
    result = run_esctl("dangling", command, UUID)

    assert result.code != 0
    assert "--accept-data-loss" in result.err
    assert fake_es.requests == []
