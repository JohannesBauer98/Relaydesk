.PHONY: init up down setup doctor check test-host test-agent check-ui test-server test-contracts contracts integration test-ui check-image
PYTHON ?= python3
CHECK_IMAGE ?= relaydesk-check
RUN_TEST = docker run --rm --network none -v "$(CURDIR)/tests:/app/tests:ro"
CONTRACTS = -v "$(CURDIR)/contracts:/app/contracts"

init:
	$(PYTHON) scripts/init.py
up: init
	docker compose up --build -d --wait
down:
	docker compose down
setup:
	$(PYTHON) -m venv .venv-dev
	.venv-dev/bin/python -m pip install -r requirements-dev.txt
	npm install --prefix .relaydesk/ui-tests --ignore-scripts --no-save playwright-core@1.51.1
doctor:
	$(PYTHON) --version
	node --version
	docker compose version
	docker info --format '{{.ServerVersion}}'
check: test-host test-agent check-ui test-server
test-host:
	$(PYTHON) -m unittest discover -s host -t . -p 'test_*.py'
test-agent:
	$(PYTHON) -m unittest discover -s agent -p 'test_*.py'
check-ui:
	@set -e; for file in $$(find ui tests -type f \( -name "*.js" -o -name "*.cjs" \)); do node --check "$$file"; done
test-ui:
	NODE_PATH="$(CURDIR)/.relaydesk/ui-tests/node_modules" node tests/ui-smoke.cjs
check-image:
	docker build -t $(CHECK_IMAGE) .
test-server: check-image
	$(RUN_TEST) $(CONTRACTS):ro $(CHECK_IMAGE) python -m unittest discover -s tests -p 'test_*.py'
test-contracts: check-image
	$(RUN_TEST) $(CONTRACTS):ro $(CHECK_IMAGE) python -m unittest tests.contracts.test_api
contracts: check-image
	$(RUN_TEST) $(CONTRACTS) $(CHECK_IMAGE) python -m tests.contracts.test_api
integration:
	sh scripts/integration.sh

.PHONY: fmt lint typecheck test-architecture verify
export PATH := $(CURDIR)/.venv-dev/bin:$(PATH)
SOURCES = server agent host relaydesk_client scripts tests
fmt:
	ruff format $(SOURCES)
lint:
	ruff check $(SOURCES)
typecheck:
	ty check host/providers relaydesk_client agent/permissions agent/runtime/lease.py
test-architecture:
	$(PYTHON) scripts/test/architecture.py
	node --experimental-vm-modules scripts/test/modules.cjs
verify: check lint typecheck test-architecture test-ui integration
