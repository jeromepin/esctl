# esctl

CLI to administer Elasticsearch, built on [cliff](https://docs.openstack.org/cliff/). Python 3.11 to 3.14, managed with uv.
Supports Elasticsearch 8 and 9, with the elasticsearch-py 8 client (it talks to 9 with its compatibility header).

## Commands

```bash
make test               # Unit tests with coverage (90% minimum)
make test-integration   # Integration tests against Elasticsearch in Docker (ES_VERSION=8.19.26 for 8.x)
make lint               # pre-commit hooks (ruff, typos, uv-lock, zizmor), ty, deptry: same as CI
make format
uv run pytest tests/cmd/node_test.py -k stats   # One test
```

## Architecture

- **Commands** are classes in `esctl/cmd/*.py`, registered as entry points in `[project.entry-points.esctl]` of `pyproject.toml`.
  A new command needs an entry there, then `uv sync` to be found.
- **Base classes** (`esctl/commands.py`): `EsctlCommand` prints free text, `EsctlLister` returns rows, `EsctlShowOne` returns key/values.
  Set `requires_cluster = False` on commands that don't call Elasticsearch: they skip credentials and pre-commands.
- **Elasticsearch client**: `Client.get()` (`esctl/elasticsearch.py`), or `self.es` in commands. It is configured after the configuration
  is loaded: never use it at import time.
- **Configuration** (`esctl/config.py`): pydantic models validate the YAML file. `ConfigFileParser.document` is the file as written:
  write back only this one, never resolved credentials.
- **Output**: `JSONToCliffFormatter` turns API responses into cliff rows, `TableKey` makes column names readable (`docs.count` to `Docs Count`).
  Colorize values only when `uses_table_formatter()` is true: colors must not reach JSON, CSV or YAML output.
  `EsctlShowOne` commands store the API response in `self.response` for `--jmespath`.

## Tests

- **Unit tests** (`tests/`) run esctl end to end with the `run_esctl` fixture. Only the HTTP node is faked: declare the responses with
  `fake_es.on("GET", "/_cluster/health", {...})`. A request without a declared response fails the test.
- **Integration tests** (`tests/integration/`) run against the Elasticsearch at `ESCTL_TEST_ELASTICSEARCH_URL`, skipped when it is not set.
  CI runs them against the latest 8.x and 9.x.
- Every warning fails the tests, deprecation warnings from Elasticsearch included.

## Conventions

- ruff with every rule and ty with every rule as an error: fix the code instead of suppressing. A `noqa` needs a comment explaining why.
- Code lines up to 120 columns, comments and docstrings up to 200.
- Commit messages are scoped [Conventional Commits](https://www.conventionalcommits.org/): `<type>(<scope>): <imperative sentence>`,
  then a body explaining why. Example: `fix(config): reject contexts without a cluster`.
  - Types: `feat`, `fix`, `perf`, `refactor`, `docs`, `test`, `build`, `ci`, `chore`, `style`, `revert`. `feat(node)!:` marks a breaking change.
  - Scopes: the command group (`config`, `node`, `index`...), an internal part (`cli`, `client`, `formatter`, `interactive`),
    or a project area (`ci`, `deps`, `docs`, `lint`, `release`, `tests`). The list is in `.pre-commit-config.yaml`: extend it there.
  - A `commit-msg` hook and CI reject other messages. The release notes group the commits by type and show the scope:
    `make release-notes` previews the next ones and the version they call for.
- Releasing is pushing a version tag (`1.13.0`, no `v`): the version comes from the tag (setuptools-scm), never edit it in `pyproject.toml`.
- Mark typos false positives (random IDs) with a trailing `# spellchecker:disable-line`.
