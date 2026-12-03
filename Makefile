SHELL:=bash
# Same uv as CI (.github/workflows)
UV_VERSION = 0.13.10
# Servers of the integration tests. CI tests the latest Elasticsearch 8.x and 9.x, and OpenSearch 2.x and 3.x
# (.github/workflows/python_lint_and_test.yml)
ES_VERSION = 9.4.10
OPENSEARCH_VERSION = 3.10.1
TEST_CONTAINER = esctl-test-server
TEST_PORT = 9201
# Password of the secured test servers: OpenSearch requires a strong one. Same in CI.
TEST_PASSWORD = Esctl-Integration-Tests-2026

install:
	@rm -rf dist/*
	uv build
	uv tool install --force --reinstall dist/esctl-*-py3-none-any.whl

# ESCTL_TEST_COMMAND_COVERAGE: fail when a command never runs (tests/command_coverage.py)
test:
	ESCTL_TEST_COMMAND_COVERAGE=1 uv run pytest --cov

# Start a disposable server in Docker, run the integration tests against it, then remove it.
# $(1): the image, $(2): the options of its security, $(3): `http`, or `https` when secured, $(4): the user when secured
define run-integration-tests
	@# A container of a previous run may still be being removed
	docker rm --force $(TEST_CONTAINER) >/dev/null 2>&1 || true
	docker run --detach --rm --name $(TEST_CONTAINER) --publish $(TEST_PORT):9200 \
		--env discovery.type=single-node \
		--env path.repo=/tmp/snapshots \
		--env cluster.routing.allocation.disk.threshold_enabled=false \
		--env "ES_JAVA_OPTS=-Xms1g -Xmx1g" \
		--env "OPENSEARCH_JAVA_OPTS=-Xms1g -Xmx1g" \
		$(2) $(1)
	trap 'docker stop $(TEST_CONTAINER) >/dev/null' EXIT; \
	for _ in {1..90}; do curl -fsk -u "$(4):$(TEST_PASSWORD)" $(3)://localhost:$(TEST_PORT)/_cluster/health >/dev/null && break; sleep 2; done; \
	ESCTL_TEST_URL=$(3)://localhost:$(TEST_PORT) ESCTL_TEST_USER=$(4) ESCTL_TEST_PASSWORD=$(TEST_PASSWORD) ESCTL_TEST_COMMAND_COVERAGE=1 \
		uv run pytest -m integration
endef

# Elasticsearch, then OpenSearch: each without security, then with TLS and authentication. Stops at the first failing run.
test-integration:
	$(call run-integration-tests,docker.elastic.co/elasticsearch/elasticsearch:$(ES_VERSION),--env xpack.security.enabled=false,http,)
	$(call run-integration-tests,docker.elastic.co/elasticsearch/elasticsearch:$(ES_VERSION),--env ELASTIC_PASSWORD=$(TEST_PASSWORD),https,elastic)
	$(call run-integration-tests,opensearchproject/opensearch:$(OPENSEARCH_VERSION),--env DISABLE_SECURITY_PLUGIN=true --env DISABLE_INSTALL_DEMO_CONFIG=true,http,)
	$(call run-integration-tests,opensearchproject/opensearch:$(OPENSEARCH_VERSION),--env OPENSEARCH_INITIAL_ADMIN_PASSWORD=$(TEST_PASSWORD),https,admin)

# The uv image puts tool executables in /usr/local/bin: no PATH setup needed
test-install:
	docker run --entrypoint=/bin/bash -v `pwd`:/tmp/esctl:ro ghcr.io/astral-sh/uv:$(UV_VERSION)-python$(shell cat .python-version)-bookworm -c "cp -r /tmp/esctl /opt && cd /opt/esctl && uv build && uv tool install dist/esctl-*-py3-none-any.whl && esctl config context list && esctl config show && esctl cluster health"

format:
	uv run ruff check --fix
	uv run ruff format

# Same checks as CI
lint:
	uv run pre-commit run --all-files
	uv run ty check
	uv run deptry .

# Preview the notes of the next GitHub Release: the commits since the last tag (see [tool.git-cliff] in pyproject.toml),
# and the version they call for: a breaking change bumps the major version, a feature the minor one, anything else the patch one
release-notes:
	@echo "Next version: $$(uvx git-cliff@2.14.2 --bumped-version 2>/dev/null)"
	@uvx git-cliff@2.14.2 --unreleased --strip all
