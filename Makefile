init:
	python3 scripts/init.py
up: init
	docker compose up --build -d --wait
down:
	docker compose down
check:
	python3 -m unittest discover -s host -t . -p 'test_*.py'
	python3 -m unittest discover -s agent -p 'test_*.py'
	node --check ui/app.js
	docker build -t relaydesk-check .
	docker run --rm --network none -v "$(CURDIR)/contracts:/app/contracts:ro" -v "$(CURDIR)/tests:/app/tests:ro" relaydesk-check python -m unittest discover -s tests -p 'test_*.py'
integration:
	sh scripts/integration.sh
.PHONY: init up down check integration

contracts:
	docker build -t relaydesk-check .
	docker run --rm --network none -v "$(CURDIR)/contracts:/app/contracts" -v "$(CURDIR)/tests:/app/tests:ro" relaydesk-check python -m tests.contracts.test_api
.PHONY: contracts
