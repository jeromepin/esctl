# Changelog

Generated from the commit messages by [git-cliff](https://git-cliff.org): run `make changelog`, don't edit it.

## Unreleased

- Update the pre-commit hooks, lint with ruff, uv and zizmor hooks
- Fake the HTTP node without elastic-transport's private API
- Test with pytest 9, fail on any warning, measure the coverage
- Harden CI, and run it on pull requests
- Test esctl against real Elasticsearch 8 and 9
- Update the dependencies and the actions weekly with Dependabot
- Validate the configuration with typed pydantic models
- Read the configuration from the XDG config directory

## 1.12.0 (2026-12-01)

- Fix warning on pkg_resources' deprecations
- Adapt node and task commands to elasticsearch-py 8
- Resolve the Elasticsearch client lazily
- tests: run commands end-to-end against a faked Elasticsearch node
- tests: stop patches started in settings tests
- Never write resolved credentials back into the config file
- Report configuration errors through public APIs and a dedicated exception
- Treat omitted optional config blocks as empty
- Explain why a context cannot be loaded
- Require at least one server per cluster in the configuration
- Read the configuration from the running app in config commands
- Abort when the external password command fails
- Only resolve credentials for commands that talk to the cluster
- Implement external_username
- Split pre-commands with shell quoting rules
- Always stop and reap pre-commands
- Abort when a pre-command fails
- Keep reading the output of background pre-commands
- Only colorize log levels on the console
- Only silence TLS warnings when certificate checks are disabled
- Stop forcing the terminal width to 120 columns
- Remove the unused --es-version option
- Fix the -q help text
- Look up package metadata by distribution name
- Give every configured server to the client
- Fix API calls rejected by elasticsearch-py 8
- Send raw requests through the client instead of the transport
- Read the raw body from stdin with `-d @-`
- Fix `cluster info` with the table formatter
- Fix `cluster allocation explain` crashes
- Make `cluster allocation explain` a key/value command
- Honor `task list --detailed`
- Fix task start time milliseconds
- Stop using APIs deprecated in elasticsearch-py 8
- Fix `index settings list`, which always crashed
- Show every shard in `cat shards`
- Fix index setting lookups across several indices
- Print the level in `logging get`
- Share the --transient/--persistent flags
- Show and set persistent node exclusions in `node exclude`
- Handle every grouped category in `migration deprecations`
- Keep color codes out of machine-readable output
- Flag default index settings in a dedicated column
- Support --jmespath and --no-pretty on every key/value command
- Keep the leading underscore of pretty keys without dots
- Hide the technical preview warning of `task list`
- Use placeholder values in the flattening docstring example
- Avoid mutable default arguments
- Lint the tests with ruff
- Require a command in every pre-command
- Fix type errors reported by ty
- Replace mypy with ty
- Update ruff from 0.8 to 0.17
- Let logging format log messages lazily
- Assign exception messages before raising
- Fix `config user list` without a users block
- Write command output to cliff's stdout
- Use pathlib for file handling
- Simplify code flagged by ruff
- Don't shadow builtins, pass booleans by keyword
- Enable pylint and pycodestyle rules
- Enable security rules
- Write tests in pytest style
- Annotate esctl
- Add type stubs for cliff
- Mark overriding methods with @override
- Make every ty rule an error
- Enable every ruff rule
- Only load the interactive shell when it starts
- Declare dev dependencies as a dependency group
- Require a uv version instead of depending on uv
- Fix typos
- Check spelling with typos in pre-commit
- Pin setuptools below 80.9 for cliff 3.2
- Install esctl with uv instead of pip and pipx
- Upgrade cliff from 3.2 to 4.14
- Drop Python 3.10, which reached its end of life in October 2026
- Support Python 3.14
- Declare the license with an SPDX expression (PEP 639)
- Keep node IDs as-is in `node stats` pretty keys
- Declare the dependencies esctl imports, check them with deptry
- Update the dependencies with security advisories
- Fix `make tag`, which also matched the Python and uv versions
- Publish releases to PyPI with trusted publishing

## 1.11.1 (2024-12-20)

- fix(raw): handle path as body with -d @...
- fix(raw): print the response in JSON
- Implement `config show` command
- add 'migration deprecations' command
- improve dev dependencies
- run isort and black everywhere
- Remove http support in favor of https-only
- move to uv and ruff
- add pyupgrade as a dev dependency
- convert syntax to Python3.10+ as its the lower supported version
- Fix shadowing on Settings' list function
- improve formatting and linting

## 1.9.0 (2021-07-13)

- Implement 'index reindex' command
- Bump version to 1.9.0

## 1.8.0 (2021-04-09)

- Move back to pytest
- Add SnapshotList tests
- Implement `node stats` command along with an experimental support for
- Implement `cat shards` command
- Fix `index list` health-based coloring
- Implement `--no-pretty` flag which prevent pretty-printing ShowOne's
- Add the jmespath flag to every ShowOne-based command
- Fix Github Actions workflows
- Improve cluster settings output
- Add external_username and external_password
- Implement the `raw` command

## 1.7.0 (2020-10-30)

- Implement `alias list` subcommand
- Implement `cat templates` subcommand
- Implement `document get` subcommand
- Add name-based filtering in `index list`

## 1.6.1 (2020-10-30)

- [index create] Take the index configuration as a JSON file either from
- Implement `task list` API
- Use `uses_table_formatter()` everywhere
- Fix: Ensure the config file is created as a YAML file
- Add some documentation in the README regarding pre-commands block

## 1.6.0 (2020-06-22)

- Move from PyTest to Ward.
- Implement repository-related commands : list, show and verify
- Fix pre_commands schema validation
- Fix an issue when a context was referencing a missing cluster
- Implement `snapshot list` command

## 1.5.0 (2020-06-05)

- Implement 'cluster info' command
- [index settings get] Handle multiple keys and indices along with
- Update Github Actions workflows
- Implement "pre_commands" block in config file.
- Implement `roles get` and `users get` subcommands
- [cat allocation] Fix a bug where the coloring was raising an exception
- Update version to 1.5.0
- [actions] Always try to build the package even if there is no tag

## 1.3.0 (2020-03-26)

- Implement `cat plugins` subcommand.

## 1.2.0 (2020-03-05)

- Bump cliff to version 3.0
- [config context list] Underline the default context
- Implement config context set subcommand to set the default context.

## 1.1.1 (2020-03-05)

- Initial commit
- Fix typos
- Enhance node hot-threads' type's help
- Fix scheme discovery
- "verify_certs" is deprecated, use ssl_context from now on
- Implement some basic test case
- Create a minimal Makefile
- Implement TestFindScheme
- Add linting based on flake8
- Format code to comply with flake8
- Add a GH Action workflow to lint and test Python code
- Remove unused, badly-written and non-3.5-compliant method
- Add ability to list clusters and users found in config file
- Return colored output only when using TableFormatter.
- [index list] Colorize index health and status
- [cat allocation] Update docstring
- [hot-threads] Fix type param
- Configure flake8 to follow black's line length
- Change print_success output
- [tests] Implement some basic tests for settings retrieval
- Remove support for Python 3.2 and 3.4 as they're EOL, and add support for 3.8
- Add some typing since support start as Python 3.5+
- Configure mypy features
- Reformat according to black
- Add dependencies for testing and linting
- Add tests for ClusterSettingsGet command
- Add an "fmt" target to format code using black
- Import and monkey-patch log_request_success from elasticsearch-py
- Display succeeded request information in debug rather than info
- Improve logging
- Move EsctlCommandWithPersistency.settings to EsctlCommand and rename it cluster_settings.
- Save find_scheme output
- Move EsctlCommand.cluster_settings to EsctlCommon
- Move objects_list_to_flat_dict from ClusterStats to EsctlCommon
- [cluster settings list] Implement cluster settings list
- Fix typos
- [cluster settings list] Convert lists to newline-separated strings
- Add index-level settings manipulation
- Implement node exclusion
- Enable verbose flag for black formatter
- Check for TableFormatter in a common method
- Improve documentation for <index> argument in index-related commands
- [index settings set] Handle missing "index." in front of setting name
- Use pre-commit and format everything using black
- Put Elasticsearch client initialization in a dedicated class
- Improve app initialization
- Implement basic `cat thread-pool` command
- Fix default config file creation
- [cat thread-pool] Fix header selection
