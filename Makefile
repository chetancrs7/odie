# Odie developer commands. Run from the repo root (on Windows, from Git Bash).
SHELL := bash

.PHONY: dev-up dev-down dev-logs \
	backend-install backend-dev backend-test backend-lint \
	db-migrate db-reset db-seed db-seed-fast db-seed-reset db-upgrade-rev db-bootstrap \
	frontend-install frontend-dev frontend-lint frontend-build \
	ci clean

# --- Local stack ---
dev-up:
	bash scripts/dev-up.sh

dev-down:
	bash scripts/dev-down.sh

dev-logs:
	docker compose logs -f

# --- Backend (`uv run` uses backend/.venv without activating it) ---
backend-install:
	cd backend && uv sync

backend-dev:
	cd backend && uv run uvicorn app.main:app --reload --port 8000

backend-test:
	cd backend && uv run pytest

backend-lint:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy app

# --- Database ---
db-migrate:
	cd backend && uv run alembic upgrade head

# Deletes all data, then recreates the empty tables.
db-reset:
	cd backend && uv run python -m scripts.reset_db

# Uses the real embedding model; the first run downloads about 90 MB.
db-seed:
	cd backend && uv run python -m scripts.seed

db-seed-fast:
	cd backend && uv run python -m scripts.seed --fast

# Deletes all data, then seeds again.
db-seed-reset:
	cd backend && uv run python -m scripts.seed --reset --fast

# Usage: make db-upgrade-rev rev=0001
db-upgrade-rev:
	cd backend && uv run alembic upgrade $(rev)

db-bootstrap:
	$(MAKE) db-migrate
	$(MAKE) db-seed-fast

# --- Frontend ---
frontend-install:
	cd frontend && npm ci

frontend-dev:
	cd frontend && npm run dev

frontend-lint:
	cd frontend && npm run lint

frontend-build:
	cd frontend && npm run build

# --- Aggregates ---
ci: backend-lint backend-test frontend-lint frontend-build

# Deletes the local database volumes as well as tool caches.
clean:
	docker compose --profile observability down -v
	rm -rf backend/.pytest_cache backend/.mypy_cache backend/.ruff_cache
	rm -rf frontend/dist frontend/node_modules/.vite
	find backend -name __pycache__ -type d -not -path '*/.venv/*' -prune -exec rm -rf {} +
