# esctl

CLI to administer Elasticsearch and OpenSearch, built on [cliff](https://docs.openstack.org/cliff/). Python 3.11 to 3.14, managed with uv.
Supports Elasticsearch 8 and 9, and OpenSearch 2 and 3, with the elasticsearch-py 8 client:
- it talks to Elasticsearch 9 with its compatibility header;
- it talks to OpenSearch through `OpenSearchCompatibleNode` (`esctl/elasticsearch.py`), which gets around the client's checks
  that the server is Elasticsearch. Commands calling an API OpenSearch doesn't have wrap the call in `self.elasticsearch_only(api)`.

## Commands

```bash
make test               # Unit tests with coverage (90% minimum)
make test-integration   # Integration tests against Elasticsearch then OpenSearch in Docker, each without then with security
                        # (ES_VERSION=8.19.26 OPENSEARCH_VERSION=2.19.8 for the older major versions)
make lint               # pre-commit hooks (ruff, typos, uv-lock, zizmor), ty, deptry: same as CI
make format
uv run pytest tests/cmd/node_test.py -k stats   # One test
```

## Architecture

- **Commands** are classes in `esctl/cmd/*.py`, registered as entry points in `[project.entry-points.esctl]` of `pyproject.toml`.
  A new command needs an entry there, then `uv sync` to be found.
- **Base classes** (`esctl/commands.py`): `EsctlCommand` prints free text, `EsctlLister` returns rows, `EsctlShowOne` returns key/values.
  Most commands only call one API: use the generic ones, a few lines each:
  - `EsctlCat`: a `_cat` API (`api = "health"`, optional `target` argument), with every returned column, `--headers` and `--sort`.
  - `EsctlShowJson`: a JSON response from `fetch()`, flattened in tables (`leading_id` when top-level keys are IDs), as is in JSON/YAML.
  - `EsctlAction`: an API changing the cluster, from `perform()`, printing its JSON response. `add_body_argument()` and `read_body()`
    read the request body from `--body FILE` or stdin.
  Set `requires_cluster = False` on commands that don't call Elasticsearch: they skip credentials and pre-commands.
- **Elasticsearch client**: `Client.get()` (`esctl/elasticsearch.py`), or `self.es` in commands. It is configured after the configuration
  is loaded: never use it at import time.
- **Configuration** (`esctl/config.py`): pydantic models validate the YAML file. `ConfigFileParser.document` is the file as written:
  show only this one, never resolved credentials. YAML goes through ruamel.yaml: `load_yaml` and `dump_yaml` (YAML 1.1 rules,
  as users write `yes` for booleans), and round-trip mode to change the file (`set_default_context`), which keeps the user's comments.
- **Output**: `JSONToCliffFormatter` turns API responses into cliff rows, `TableKey` makes column names readable (`docs.count` to `Docs Count`).
  Colorize values only when `uses_table_formatter()` is true: colors must not reach JSON, CSV or YAML output.
  `EsctlShowOne` commands store the API response in `self.response` for `--jmespath`.

## Tests

- **Unit tests** (`tests/`) run esctl end to end with the `run_esctl` fixture. Only the HTTP node is faked: declare the responses with
  `fake_es.on("GET", "/_cluster/health", {...})`. A request without a declared response fails the test.
- **Integration tests** (`tests/integration/`) run against the Elasticsearch or OpenSearch at `ESCTL_TEST_URL`, skipped when it is not set.
  CI runs them against the latest Elasticsearch 8.x and 9.x, and OpenSearch 2.x and 3.x. The `distribution` fixture tells which one runs.
  Each server runs twice, in CI and in the Makefile: without security, then with TLS and authentication (`ESCTL_TEST_USER` and
  `ESCTL_TEST_PASSWORD`). The `secured` fixture tells which: a test must pass in both modes.
- `fake_es.opensearch = True` makes the unit tests' fake answer like OpenSearch.
- Every warning fails the tests, deprecation warnings from Elasticsearch included.
- **API contract**: every request reaching the fake must follow the API specifications (`tests/api_contract.py`): an existing route,
  in Elasticsearch and in OpenSearch (unless listed in `ELASTICSEARCH_ONLY`), with declared query parameters only. The body of the
  routes where esctl builds it (`BODY_CHECKED`: add a route there when a command builds a body) must match the specification schema.
  `CORRECTIONS` fixes the mistakes of the specifications, each with its reason. The specifications are compact versions of the
  official ones (`tests/api_specs`): update them with `scripts/update_api_specs.py`.
  Mark a test sending invalid requests on purpose with `@pytest.mark.no_api_contract`.
- **Command coverage**: with `ESCTL_TEST_COMMAND_COVERAGE=1` (CI, `make test`, `make test-integration`), the session fails when a
  command talking to a cluster never ran, against the fake or against the server (`tests/command_coverage.py`). A new command needs
  a unit test and an integration test. When the test servers can't run it successfully, check that it reaches its API with
  `run_esctl(..., expected_error="...")` (see `tests/integration/unusual_commands_test.py`).

## Conventions

- ruff with every rule and ty with every rule as an error: fix the code instead of suppressing. A `noqa` needs a comment explaining why.
- Code lines up to 120 columns, comments and docstrings up to 200.
- Commit messages are scoped [Conventional Commits](https://www.conventionalcommits.org/): `<type>(<scope>): <imperative sentence>`,
  then a body explaining why. Example: `fix(config): reject contexts without a cluster`.
  - Types: `feat`, `fix`, `perf`, `refactor`, `docs`, `test`, `build`, `ci`, `chore`, `style`, `revert`. `feat(node)!:` marks a breaking change.
  - Scopes: the command group (`config`, `node`, `index`, `template`, `data-stream`...), an internal part (`cli`, `client`, `formatter`, `interactive`),
    or a project area (`ci`, `deps`, `docs`, `lint`, `release`, `tests`). The list is in `.pre-commit-config.yaml`: extend it there.
  - A `commit-msg` hook and CI reject other messages. The release notes group the commits by type and show the scope:
    `make release-notes` previews the next ones and the version they call for.
- Releasing is pushing a version tag (`1.13.0`, no `v`): the version comes from the tag (setuptools-scm), never edit it in `pyproject.toml`.
- Mark typos false positives (random IDs) with a trailing `# spellchecker:disable-line`.
