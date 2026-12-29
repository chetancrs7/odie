# Odie developer commands. Run from the repo root (on Windows, from Git Bash).
SHELL := bash

# Seeds the SSM parameter on the first apply; override with `make tf-apply ODDS_API_KEY=...`.
ODDS_API_KEY ?= PLACEHOLDER_SET_ME

.PHONY: dev-up dev-down dev-logs \
	backend-install backend-dev backend-test backend-lint \
	db-migrate db-reset db-seed db-seed-fast db-seed-reset db-upgrade-rev db-bootstrap \
	frontend-install frontend-dev frontend-lint frontend-test frontend-build \
	tf-init tf-plan tf-apply tf-destroy tf-fmt tf-validate tf-verify \
	lambda-invoke ingest-local sync-ticks ingest-all \
	download-data train-quant upload-model eval-quant quant-bootstrap \
	run-graph run-graph-quick run-graph-deep run-graph-json run-graph-mcp \
	mcp-run mcp-inspect-list mcp-inspect-call \
	api-dev api-docs refresh-board-local \
	build-rag-dataset eval-rag eval-rag-llm \
	build-eval-dataset evals evals-llm evals-write-baseline evals-report \
	observability-up observability-down langfuse-smoke \
	security-scan \
	docker-build-backend prod-readiness prod-seed prod-board-refresh \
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

# The same as backend-dev
api-dev:
	cd backend && uv run uvicorn app.main:app --reload --port 8000

api-docs:
	@echo "Swagger UI: http://localhost:8000/docs"
	@echo "OpenAPI JSON: http://localhost:8000/openapi.json"

# Needs a running API. Fetches no new odds.
refresh-board-local:
	cd backend && uv run python -m scripts.refresh_board --api-url http://localhost:8000 --internal-token "$$(grep '^INTERNAL_API_TOKEN=' .env | cut -d= -f2-)" --skip-ingest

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

frontend-test:
	cd frontend && npm test

frontend-build:
	cd frontend && npm run build

# --- Terraform (LocalStack) ---
tf-init:
	cd infra/terraform && terraform init

tf-plan:
	cd infra/terraform && terraform plan -var="odds_api_key=$(ODDS_API_KEY)" -out=tfplan

# Applies the saved plan from tf-plan; without one, or if it is stale, plans and applies afresh.
tf-apply:
	@if ! curl -sf http://localhost:4566/_localstack/health > /dev/null; then echo "LocalStack is not running — run 'make dev-up' first"; exit 1; fi
	cd infra/terraform && (terraform apply -auto-approve tfplan 2>/dev/null || terraform apply -auto-approve -var="odds_api_key=$(ODDS_API_KEY)") && rm -f tfplan

tf-destroy:
	cd infra/terraform && terraform destroy -auto-approve -var="odds_api_key=$(ODDS_API_KEY)"

tf-fmt:
	cd infra/terraform && terraform fmt -recursive

tf-validate:
	cd infra/terraform && terraform validate

tf-verify:
	cd backend && uv run python -m scripts.verify_aws_resources

# --- Odds ingestion ---
# Needs `make dev-up` (LocalStack runs the Lambda through the Docker socket) and `make tf-apply`.
# MSYS_NO_PATHCONV stops Git Bash from rewriting /tmp into a Windows path.
lambda-invoke:
	export MSYS_NO_PATHCONV=1; docker exec $$(docker compose ps -q localstack) awslocal lambda invoke --function-name odie-fetch-odds --payload '{"force_synthetic": true}' /tmp/lambda_out.json && docker exec $$(docker compose ps -q localstack) cat /tmp/lambda_out.json

# Runs the same handler without the Lambda runtime.
ingest-local:
	cd backend && uv run python -m scripts.run_ingest_local --force-synthetic

sync-ticks:
	cd backend && uv run python -m scripts.sync_ticks_to_postgres

ingest-all:
	$(MAKE) tf-apply
	$(MAKE) lambda-invoke
	$(MAKE) sync-ticks

# --- Quant model ---
# Keeps files that are already there; add --force to the command to refresh them.
download-data:
	cd backend && uv run python -m scripts.download_football_data

# Needs `make dev-up`, `make tf-apply` and `make db-migrate` for the S3 and Postgres steps.
train-quant:
	cd backend && uv run python -m scripts.train_quant --upload

# The same as train-quant for now: training always uploads.
upload-model:
	cd backend && uv run python -m scripts.train_quant --upload

eval-quant:
	cd backend && uv run python -m scripts.eval_quant

quant-bootstrap:
	$(MAKE) download-data
	$(MAKE) train-quant

# --- Agent graph ---
# Needs a seeded database, and GROQ_API_KEY for everything but the list.
run-graph:
	cd backend && uv run python -m scripts.run_graph --list-matches

# These analyze the first match of the list.
run-graph-quick:
	cd backend && uv run python -m scripts.run_graph --match-id $$(uv run python -m scripts.run_graph --list-matches | head -1 | awk '{print $$1}') --selection 1x2_home --depth quick

run-graph-deep:
	cd backend && uv run python -m scripts.run_graph --match-id $$(uv run python -m scripts.run_graph --list-matches | head -1 | awk '{print $$1}') --selection 1x2_home --depth deep

run-graph-json:
	cd backend && uv run python -m scripts.run_graph --match-id $$(uv run python -m scripts.run_graph --list-matches | head -1 | awk '{print $$1}') --selection 1x2_home --depth deep --json

# --- MCP server ---
# Starts the server on stdio, where it waits for an MCP client. Stop it with Ctrl+C.
mcp-run:
	cd backend && uv run python -m scripts.mcp_entrypoint

mcp-inspect-list:
	cd backend && uv run python -m scripts.inspect_mcp list

# Example: make mcp-inspect-call tool=search_precedents args='{"query": "sharp move", "k": 3}'
mcp-inspect-call:
	@if [ -z '$(tool)' ] || [ -z '$(args)' ]; then echo "Usage: make mcp-inspect-call tool=<name> args='<json>'"; exit 1; fi
	cd backend && uv run python -m scripts.inspect_mcp call $(tool) --args '$(args)'

# Every deep run reads its data through the MCP server.
run-graph-mcp: run-graph-deep

# --- Retrieval evals ---
# Need a database with real embeddings, see README.
build-rag-dataset:
	cd backend && uv run python -m scripts.build_rag_eval_dataset

eval-rag:
	cd backend && uv run python -m scripts.eval_rag

# Also grades the line analyst's answers. Needs GROQ_API_KEY.
eval-rag-llm:
	cd backend && uv run python -m scripts.eval_rag --with-llm

# --- Evals of the whole pipeline ---
# Writes backend/evals/full_eval_dataset.json from the list in the script.
build-eval-dataset:
	cd backend && uv run python -m scripts.build_full_eval_dataset

# No database, network or LLM.
evals:
	cd backend && uv run pytest tests/evals/ -v -m "not llm_eval"

# Also runs the graph with real LLMs and grades its texts. Needs GROQ_API_KEY.
evals-llm:
	cd backend && RUN_LLM_EVAL=1 uv run pytest tests/evals/ -v

# Later runs are compared with this file. Commit it.
evals-write-baseline:
	cd backend && uv run python -m scripts.run_evals --write-baseline

evals-report:
	cd backend && uv run python -m scripts.run_evals

# --- Observability ---
# Langfuse at http://localhost:3000. Needs about 2 GB of memory and downloads images at first.
observability-up:
	docker compose --profile observability up -d

# Stops Langfuse only, and keeps its data.
observability-down:
	docker compose --profile observability stop langfuse langfuse-worker langfuse-minio langfuse-redis langfuse-clickhouse langfuse-postgres

langfuse-smoke:
	cd backend && uv run python -m scripts.langfuse_smoke

# --- Security ---
# Checks of the source, the routes and the settings. No database or network.
security-scan:
	cd backend && uv run pytest tests/core/test_secret_hygiene.py tests/core/test_iam_least_privilege.py tests/core/test_route_auth_inventory.py tests/core/test_production_validation.py tests/core/test_security_headers.py -v

# --- Production, see docs/deploy.md ---
docker-build-backend:
	docker build -t odie-backend:local ./backend

# Checks the settings in the environment, e.g. `make prod-readiness ARGS="--check-db --check-oidc"`
prod-readiness:
	cd backend && uv run python -m scripts.check_prod_readiness $(ARGS)

# Fills the board of the deployed API. Both need ODIE_API_URL and ODIE_INTERNAL_TOKEN.
prod-seed:
	@if [ -z "$$ODIE_API_URL" ] || [ -z "$$ODIE_INTERNAL_TOKEN" ]; then echo "Set ODIE_API_URL and ODIE_INTERNAL_TOKEN first, see docs/deploy.md, section 9"; exit 1; fi
	cd backend && uv run python -m scripts.refresh_board --json

# The same as a scheduled run
prod-board-refresh:
	cd backend && uv run python -m scripts.refresh_board --wait-healthz 180 --max-matches 8 --json

# --- Aggregates ---
ci: backend-lint backend-test frontend-lint frontend-test frontend-build

# Deletes the local database volumes as well as tool caches.
clean:
	docker compose --profile observability down -v
	rm -rf backend/.pytest_cache backend/.mypy_cache backend/.ruff_cache
	rm -rf frontend/dist frontend/node_modules/.vite
	find backend -name __pycache__ -type d -not -path '*/.venv/*' -prune -exec rm -rf {} +
