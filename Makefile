.PHONY: init up down setup doctor check test-scripts test-host test-agent check-ui test-server test-contracts contracts integration test-ui check-image
PYTHON ?= python3
export PYTHONPATH := $(CURDIR)/apps/agent:$(CURDIR)/apps/host:$(CURDIR)/apps/server:$(CURDIR)/packages$(if $(PYTHONPATH),:$(PYTHONPATH))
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
	.venv-dev/bin/python -m pip install "pip>=21.3"
	.venv-dev/bin/python -m pip install -r requirements-dev.txt -e .
	npm install --prefix .relaydesk/ui-tests --ignore-scripts --no-save playwright-core@1.51.1
doctor:
	$(PYTHON) --version
	node --version
	docker compose version
	docker info --format '{{.ServerVersion}}'
check: test-parity test-scripts test-host test-agent check-ui test-server
test-scripts:
	$(PYTHON) -m unittest discover -s tests/unit/scripts -t .
test-host:
	$(PYTHON) -m unittest discover -s tests/unit/host -t . -p 'test_*.py'
test-agent:
	$(PYTHON) -m unittest discover -s tests/unit/agent -t .
	$(PYTHON) -m unittest discover -s tests/unit/native -t .
check-ui:
	node --check apps/website/site.js
	node tests/unit/console/logging.mjs
	node tests/unit/console/core.mjs
	node tests/unit/console/modules.cjs
	@set -e; for file in $$(find apps/console tests -type f \( -name "*.js" -o -name "*.cjs" \)); do node --check "$$file"; done
test-ui:
	NODE_PATH="$(CURDIR)/.relaydesk/ui-tests/node_modules" node tests/smoke/console.cjs
check-image:
	docker build -t $(CHECK_IMAGE) .
test-server: check-image
	$(RUN_TEST) $(CONTRACTS):ro $(CHECK_IMAGE) python -m unittest discover -s tests/unit/server -t .
	$(RUN_TEST) $(CONTRACTS):ro $(CHECK_IMAGE) python -m unittest tests.contracts.test_api
test-contracts: check-image
	$(RUN_TEST) $(CONTRACTS):ro $(CHECK_IMAGE) python -m unittest tests.contracts.test_api
contracts: check-image
	$(RUN_TEST) $(CONTRACTS) $(CHECK_IMAGE) python -m tests.contracts.test_api
integration:
	sh scripts/checks/integration.sh

.PHONY: fmt lint typecheck test-architecture verify
export PATH := $(CURDIR)/.venv-dev/bin:$(PATH)
SOURCES = apps packages agent.py host.py scripts tests
fmt:
	ruff format $(SOURCES)
lint:
	ruff check $(SOURCES)
typecheck:
	ty check apps/host/host/providers packages/relaydesk_client apps/agent/agent/permissions apps/agent/agent/runtime/lease.py
test-architecture:
	$(PYTHON) scripts/checks/architecture.py
	node --experimental-vm-modules scripts/checks/modules.cjs
verify: check lint typecheck test-architecture test-ui integration

.PHONY: security
security:
	bash scripts/checks/security.sh

# The Checks workflow runs lint on every push and pull request.
ifeq ($(GITHUB_ACTIONS),true)
lint: security
endif

.PHONY: release-native release-sign release-verify
release-native:
	$(PYTHON) scripts/release/native.py build
release-sign: test-parity
	$(PYTHON) scripts/release/native.py sign
release-verify:
	$(PYTHON) scripts/release/native.py verify

.PHONY: sync-release test-parity
sync-release:
	$(PYTHON) scripts/release/sync.py --write
test-parity:
	$(PYTHON) scripts/release/sync.py
	node tests/unit/console/agent-parity.mjs

.PHONY: test-coverage
test-coverage: check-image
	CHECK_IMAGE="$(CHECK_IMAGE)" bash scripts/checks/coverage.sh

.PHONY: release-prepare release-site-check
release-prepare:
	$(PYTHON) -m scripts.release.local prepare
	$(MAKE) test-parity
release-site-check: test-parity
	$(PYTHON) -m scripts.release.local verify-live
