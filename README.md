<h1 align="center">
  <br/>
  Esctl
  <br/>
</h1>

<h4 align="center">A Command-Line Interface designed to ease Elasticsearch administration.</h4>

<p align="center">
  <a href="https://github.com/jeromepin/esctl/actions/workflows/python_lint_and_test.yml?query=branch%3Amaster">
    <img src="https://github.com/jeromepin/esctl/actions/workflows/python_lint_and_test.yml/badge.svg?branch=master" alt="Lint and test status">
  </a>
  <a href="https://github.com/jeromepin/esctl/actions/workflows/publish-to-pypi.yml">
    <img src="https://github.com/jeromepin/esctl/actions/workflows/publish-to-pypi.yml/badge.svg" alt="Publish status">
  </a>
  <a href="https://pypi.org/project/esctl/">
    <img src="https://img.shields.io/pypi/v/esctl" alt="PyPI version">
  </a>
</p>

<p align="center">
  <a href="#key-features">Key Features</a> •
  <a href="#installation">Installation</a> •
  <a href="#how-to-use">How To Use</a> •
  <a href="#examples">Examples</a> •
  <a href="#license">License</a> •
  <a href="#developing">Developing</a>
</p>

<hr/>

Esctl is a CLI tool for Elasticsearch. [I designed it](https://jeromepin.fr/posts/esctl-managing-elasticsearch-from-command-line/) to shorten huge `curl` commands Elasticsearch operators were running like :

```bash
curl -XPUT --user "john:doe" 'http://elasticsearch.example.com:9200/_cluster/settings' -d '{
    "transient" : {
        "cluster.routing.allocation.enable": "NONE"
    }
}'
```

The equivalent with `esctl` is

```bash
esctl cluster routing allocation enable none
```

## Key Features

* Works with **Elasticsearch** 8 and 9, and **OpenSearch** 2 and 3 (see [OpenSearch](#opensearch) for the differences)
* **Easy to use CLI** rather than long curl commands (thanks to [cliff](https://github.com/openstack/cliff))
* **Cluster**: health, info, stats, state, settings, allocation explanation, reroute, pending tasks, voting exclusions, remote clusters
* **Nodes**: list, info, stats, usage, hot threads, allocation exclusion, secure settings reload
* **Indices**: create, delete, open, close, list, show, stats, settings, mappings, refresh, flush, force merge, cache clearing, blocks,
  rollover, shrink, split, clone, reindex, segments, recovery, shard stores, analyze, query validation
* **Aliases**, **index templates** (composable, component and legacy), **data streams** and **dangling indices**
* **Snapshots and repositories**: create, restore, clone, status, delete, cleanup
* **Ingest pipelines** and **stored scripts**
* **Tasks**: list, show, cancel
* Every **`_cat` API**
* `raw` command to perform raw HTTP calls when esctl doesn't provide a nice interface for a given route.
* Per-module **log configuration**
* X-Pack APIs : **users** and **roles**
* **Multiple output formats** : table, csv, json, value, yaml
* [JMESPath](https://jmespath.org/) queries using the `--jmespath` flag
* Colored output !
* Run arbitrary pre-commands before issuing the call to Elasticsearch (like running `kubectl port-forward` for example)
* Fetch cluster's credentials from external commands instead of having them shown in cleartext in the config file

Commands changing the cluster from a JSON document (templates, pipelines, mappings...) read it from a file with `--body PATH`, or from stdin:

```bash
esctl pipeline set logs --body pipeline.json
echo '{"index_patterns": ["logs-*"], "data_stream": {}}' | esctl template index set logs
```

### OpenSearch

OpenSearch lacks some Elasticsearch APIs: on OpenSearch, these commands stop and explain it.

* `migration deprecations`, `users get`, `roles get`
* `cat component-templates`, `index disk-usage`, `index field-usage`
* `data-stream lifecycle get|set|delete|explain`, `data-stream promote`, `data-stream migrate`
* `data-stream modify` before OpenSearch 3.8

`cat snapshots` needs a repository name on OpenSearch.

## Installation

Esctl is installed as a [uv](https://docs.astral.sh/uv/) tool, in its own isolated environment.

### From PyPI

```bash
uv tool install esctl
```

### From source

```bash
uv tool install git+https://github.com/jeromepin/esctl.git
```


## How To Use

Esctl reads its configuration from `$XDG_CONFIG_HOME/esctl/config.yml` (`~/.config/esctl/config.yml` by default).
esctl creates this file on the first start if it doesn't exist. Select another file with `--config`.

> [!NOTE]
> Before esctl 1.13, the configuration was in `~/.esctlrc`. esctl still reads it when `~/.config/esctl/config.yml` doesn't exist.
> To move it: `mkdir -p ~/.config/esctl && mv ~/.esctlrc ~/.config/esctl/config.yml`

An example configuration:

```yaml
clusters:
  bar:
    servers:
      - https://bar.example.com

users:
  john-doe:
    username: john
    external_password:
      command:
        run: kubectl --context=bar --namespace=baz get secrets -o json my-secret | jq -r '.data.password||@base64d'

contexts:
  foo:
    user: john-doe
    cluster: bar

default-context: foo
```

Instead of storing them in clear text, `username` and `password` can be retrieved from the output of a shell command with `external_username` and `external_password`. esctl stops if the command fails or prints nothing.

### Validating the configuration in your editor

`esctl config schema` prints the [JSON Schema](https://json-schema.org/) of the configuration file. Editors that use
[yaml-language-server](https://github.com/redhat-developer/yaml-language-server) (VS Code, Neovim, Zed, Helix...) can
then validate and complete the file:

```bash
esctl config schema > ~/.config/esctl/schema.json
```

Then add this line at the top of `config.yml`:

```yaml
# yaml-language-server: $schema=schema.json
```

### Running pre-commands

Sometimes, you need to execute a shell command right before running the `esctl` command. Like running a `kubectl port-forward` in order to connect to your Kubernetes cluster.
There is a `pre_commands` block inside the context which can take care of that :

```yaml
clusters:
  remote-kubernetes:
    servers:
    - http://localhost:9200
contexts:
  my-distant-cluster:
    cluster: remote-kubernetes
    pre_commands:
    - command: kubectl --context=my-kubernetes-context --namespace=elasticsearch port-forward svc/elasticsearch 9200
      wait_for_exit: false
      wait_for_output: Forwarding from
    user: john-doe
```

Along with `command`, you can pass two options :
* `wait_for_exit` (_default_: `true`) : wait for the command to exit before continuing. Usually set to `false` when the command is running in the foreground.
* `wait_for_output` : if `wait_for_exit` is `false`, look for a specific output in the command's stdout. The string to look-for is interpreted as a regular expression passed to Python's [re.compile()](https://docs.python.org/3/library/re.html#re.compile).

esctl stops before sending any request if a pre-command waited for exits with a non-zero code, or exits before printing a line matching `wait_for_output`.


## Examples

<p align="center">
  <img src="node-list-sample.png" alt="node-list sample">
</p>


## License

`esctl` is licensed under the GNU GPLv3. See the [LICENSE](LICENSE) file.

## Developing

Install [uv](https://docs.astral.sh/uv/), then:

```bash
uv sync                    # Create the virtual environment
uv run pre-commit install  # Check the changes and the commit message on each commit
make install               # Install the working copy as the `esctl` uv tool
```

Commit messages are scoped [Conventional Commits](https://www.conventionalcommits.org/), like `fix(config): reject contexts without a cluster`:
the release notes are grouped by type and show the scope. See [CLAUDE.md](CLAUDE.md#conventions) for the types and the scopes.

### Run tests

```bash
make test               # Unit tests, against a faked Elasticsearch, with the coverage
make test-integration              # Integration tests, against a real Elasticsearch in Docker, without then with security (ES_VERSION=8.19.26 for 8.x)
make test-integration-opensearch   # Same against OpenSearch (OPENSEARCH_VERSION=2.19.8 for 2.x)
```

### Format and lint code

```bash
make format
make lint     # Same checks as CI: pre-commit hooks, ty and deptry
```

### Release

Tag a commit of master with the version, then push the tag:

```bash
make release-notes                 # Preview the release notes, and the version the commits call for
git tag 1.13.0 && git push origin 1.13.0
```

The version of the package comes from the tag. The publish workflow runs the tests, builds the package, publishes it to PyPI,
and creates the GitHub Release with the commit messages since the previous tag as notes.

See the [releases](https://github.com/jeromepin/esctl/releases) for the changes of each version, and [SECURITY.md](SECURITY.md) to report a vulnerability.
