.PHONY: help test qa e2e web serve reproduce ci docker-up docker-down test-env-up test-env-down

help:
	@echo "test        run eval-harness unit tests"
	@echo "qa          run web console contract/read-only tests"
	@echo "e2e         Playwright browser smoke (needs server + Edge)"
	@echo "web         install and build the React console"
	@echo "serve       start the read-only console API on :8000"
	@echo "reproduce   replay the full 4-version ladder + calibration"
	@echo "ci          replay gate used by GitHub Actions"
	@echo "docker-up   build and start the isolated console on :8010"
	@echo "docker-down stop only the triage-console compose project"
	@echo "test-env-up build and start the Test/QA environment on :8011"
	@echo "test-env-down stop only the triage-console-test compose project"

test:
	python -m unittest discover -s tests -t .

qa:
	python -m unittest qa.test_api -v

e2e:
	cd web && npm run e2e

web:
	cd web && npm install --ignore-scripts && npm run build

serve:
	python -m uvicorn server.app:app --host 127.0.0.1 --port 8000

reproduce:
	python -m evalharness ladder --mode replay --calibrate

ci:
	python scripts/ci_check.py

docker-up:
	docker compose -f docker-compose.console.yml up -d --build

docker-down:
	docker compose -f docker-compose.console.yml down

test-env-up:
	docker compose -f docker-compose.test.yml up -d --build

test-env-down:
	docker compose -f docker-compose.test.yml down
