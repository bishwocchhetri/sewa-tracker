# Sewa Tracker — developer and operator commands.
# Run `make help` for the list. Python commands use backend/.venv by default.
SHELL := /bin/bash
ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
BACKEND := $(ROOT)/backend
PY := $(BACKEND)/.venv/bin/python
PIP := $(BACKEND)/.venv/bin/pip
PYTEST := $(BACKEND)/.venv/bin/pytest
COMPOSE_DEV := docker compose
COMPOSE_PROD := docker compose --env-file .env.prod -f docker-compose.prod.yml
# WeasyPrint native libraries when running on the build host (not needed in Docker).
WP_LIBS ?= /tmp/wplibs/lib

.PHONY: help venv install dev seed migrate test cov lint typecheck security audit e2e \
        check-js up down logs ps prod-up prod-down prod-logs backup restore \
        import-addresses rotate-keys loadtest zip clean

help:
	@echo "Sewa Tracker commands:"
	@echo "  make venv            Create backend/.venv"
	@echo "  make install         Install backend runtime + dev dependencies"
	@echo "  make migrate         Run Alembic migrations against DATABASE_URL"
	@echo "  make seed            Migrate and seed demo data"
	@echo "  make dev             Run API on :8000 with local SQLite (no Docker required)"
	@echo "  make test            Run pytest"
	@echo "  make cov             Run pytest with coverage (fails under 80%)"
	@echo "  make lint            ruff check backend"
	@echo "  make typecheck       mypy backend/app"
	@echo "  make security        bandit + pip-audit"
	@echo "  make check-js        node --check every frontend JS file + i18n JSON parity"
	@echo "  make e2e             Playwright E2E (needs running server + Chromium)"
	@echo "  make up / down       Development Docker Compose stack (Postgres, Redis, ClamAV, API, worker)"
	@echo "  make prod-up / prod-down   Production Compose stack + nginx"
	@echo "  make backup / restore      Database + storage backup/restore (prod compose)"
	@echo "  make import-addresses FILE=samples/addresses-sample.csv"
	@echo "  make rotate-keys     Re-encrypt sensitive fields with first FERNET_KEYS entry"
	@echo "  make loadtest HOST=http://127.0.0.1:8000"
	@echo "  make zip             Build ../sewa-tracker-final.zip (excludes secrets/artifacts)"

venv:
	python3 -m venv $(BACKEND)/.venv
	$(PIP) install --upgrade pip
	$(PIP) install -r $(BACKEND)/requirements-dev.txt

install:
	$(PIP) install -r $(BACKEND)/requirements-dev.txt

migrate:
	cd $(BACKEND) && $(BACKEND)/.venv/bin/alembic upgrade head

seed:
	PYTHON=$(PY) bash $(ROOT)/scripts/seed.sh

dev:
	cd $(BACKEND) && $(PY) -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

test:
	cd $(BACKEND) && $(PYTEST) tests -q

cov:
	cd $(BACKEND) && LD_LIBRARY_PATH=$(WP_LIBS)$$LD_LIBRARY_PATH $(PYTEST) tests -q --cov=app --cov-report=term-missing:skip-covered --cov-fail-under=80

lint:
	cd $(BACKEND) && .venv/bin/ruff check app tests

typecheck:
	cd $(BACKEND) && .venv/bin/mypy app

security:
	cd $(BACKEND) && .venv/bin/bandit -q -r app -ll -x tests
	cd $(BACKEND) && .venv/bin/pip-audit -r requirements.txt || true

audit:
	cd $(BACKEND) && .venv/bin/pip-audit -r requirements.txt

check-js:
	@for f in $(ROOT)/frontend/js/*.js $(ROOT)/frontend/js/components/*.js $(ROOT)/frontend/js/pages/*.js $(ROOT)/frontend/sw.js; do node --check "$$f" || exit 1; done
	@$(PY) $(ROOT)/scripts/check_i18n.py
	@echo "JS syntax and i18n checks passed."

e2e:
	E2E_BASE_URL=$${E2E_BASE_URL:-http://127.0.0.1:8000} bash $(ROOT)/scripts/run_e2e.sh

up:
	$(COMPOSE_DEV) up --build -d

down:
	$(COMPOSE_DEV) down --remove-orphans

logs:
	$(COMPOSE_DEV) logs -f api worker

ps:
	$(COMPOSE_DEV) ps

prod-up:
	$(COMPOSE_PROD) up -d --build

prod-down:
	$(COMPOSE_PROD) down

prod-logs:
	$(COMPOSE_PROD) logs -f nginx api worker

backup:
	bash $(ROOT)/scripts/backup.sh

restore:
	bash $(ROOT)/scripts/restore.sh

import-addresses:
	$(PY) $(ROOT)/scripts/import_addresses.py --file $${FILE:-$(ROOT)/samples/addresses-sample.csv}

rotate-keys:
	$(PY) $(ROOT)/scripts/rotate_keys.py

loadtest:
	cd $(BACKEND) && .venv/bin/locust -f $(ROOT)/scripts/loadtest.py --host $${HOST:-http://127.0.0.1:8000} --headless -u $${USERS:-20} -r 2 -t $${DURATION:-30s} --only-summary

zip:
	cd $(ROOT)/.. && bash $(ROOT)/scripts/build_zip.sh

clean:
	rm -rf $(BACKEND)/.pytest_cache $(BACKEND)/.mypy_cache $(BACKEND)/.ruff_cache $(BACKEND)/.coverage $(BACKEND)/htmlcov
	find $(ROOT) -name '__pycache__' -type d -prune -exec rm -rf {} +
