SHELL:=bash
# Same uv as CI (.github/workflows)
UV_VERSION = 0.13.10
# Elasticsearch of `make test-integration`: CI tests the latest 8.x and 9.x (.github/workflows/python_lint_and_test.yml)
ES_VERSION = 9.4.10
ES_CONTAINER = esctl-test-elasticsearch
ES_PORT = 9201

install:
	@rm -rf dist/*
	uv build
	uv tool install --force --reinstall dist/esctl-*-py3-none-any.whl

test:
	uv run pytest --cov

# Start a disposable Elasticsearch in Docker, run the integration tests against it, then remove it
test-integration:
	docker run --detach --rm --name $(ES_CONTAINER) --publish $(ES_PORT):9200 \
		--env discovery.type=single-node \
		--env xpack.security.enabled=false \
		--env path.repo=/tmp/snapshots \
		--env cluster.routing.allocation.disk.threshold_enabled=false \
		--env "ES_JAVA_OPTS=-Xms1g -Xmx1g" \
		docker.elastic.co/elasticsearch/elasticsearch:$(ES_VERSION)
	trap 'docker stop $(ES_CONTAINER) >/dev/null' EXIT; \
	for _ in {1..60}; do curl -fs http://localhost:$(ES_PORT)/_cluster/health >/dev/null && break; sleep 2; done; \
	ESCTL_TEST_ELASTICSEARCH_URL=http://localhost:$(ES_PORT) uv run pytest -m integration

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
