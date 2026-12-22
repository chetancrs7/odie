# Odie

**Understand why the line moves — before you bet.**

## What is Odie

Odie is an AI-powered analyzer for football betting odds. Pick a match and a market (1X2, Over/Under 2.5 or BTTS) and Odie explains why the line moved, whether sharp money, public hype or news is behind it, and returns a verdict: **VALUE BET**, **TRAP — PASS**, **WAIT** or **NO SIGNAL**.

## Local development

You need Docker with Compose v2, [uv](https://docs.astral.sh/uv/), Node 20.19+ (or 22.12+), GNU Make and Bash. uv downloads a suitable Python (3.11–3.13) if you don't have one.

On Windows, run everything from Git Bash and install Make with `winget install ezwinports.make`.

```bash
# 1. Clone
git clone https://github.com/chetancrs7/odie.git
cd odie

# 2. Create the env files
cp .env.example .env
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env

# 3. Start Postgres, LocalStack and Keycloak, and wait until they are healthy
make dev-up

# 4. Backend: http://localhost:8000/docs
make backend-install
make db-bootstrap   # create the tables and add sample data
make backend-dev

# 5. Frontend, in a second terminal: http://localhost:5173
make frontend-install
make frontend-dev
```

Other commands:

| Command | What it does |
| --- | --- |
| `make ci` | Runs all linters, the tests and the frontend build |
| `make db-migrate` | Applies database migrations |
| `make db-seed-fast` | Adds sample data with hash-based embeddings (no model download) |
| `make db-seed` | Adds sample data with real embeddings; the first run downloads about 90 MB |
| `make db-seed-reset` | **Deletes all data**, then runs the fast seed |
| `make db-reset` | **Deletes all data** and recreates empty tables |
| `make dev-logs` | Follows the container logs |
| `make dev-down` | Stops the stack and keeps its data |
| `make clean` | Stops the stack, **deletes its data volumes** and clears tool caches |

If `make dev-up` reports `port is already allocated`, another program is using one of the ports below. Stop it and run the command again.

## Services

| Service | Address | Credentials |
| --- | --- | --- |
| Postgres (pgvector) | `localhost:5432`, database `odie` | `odie` / `odie_dev_pw` |
| LocalStack | <http://localhost:4566> | any, e.g. `test` / `test` |
| Keycloak | <http://localhost:8080> | admin: `admin` / `admin`; realm `odie`: `testuser` / `testuser` |
| Langfuse (optional) | <http://localhost:3000> | `admin@odie.local` / `odie-langfuse-dev` |
| Langfuse Postgres (optional) | `localhost:5433`, database `langfuse` | `langfuse` / `langfuse` |

These credentials are for local development only.

### Langfuse

Langfuse is off by default to keep the stack light. Start it with:

```bash
docker compose --profile observability up -d
```

The first start creates the user, the project and the API keys from `.env.example`. If the project is missing, sign in at <http://localhost:3000>, create an organization and a project, generate keys under **Settings → API Keys**, and put them in `.env` and `backend/.env`.

The server is Langfuse v2, so the Python SDK is held at v2 as well; newer SDKs need a newer server.

### Keycloak

The `odie` realm is imported when the container starts. If it is missing, run `bash scripts/seed-keycloak.sh`, which is safe to run more than once.

### LocalStack

The image is pinned to 4.14.0, the last release that runs without a LocalStack account. Saving state across restarts needs a LocalStack license, so resources are lost when the container restarts.

### Sample data

Seeding does nothing if the database already has matches. Fast embeddings only match identical text, so to try real similarity search, delete the data and seed again with the model:

```bash
cd backend
uv run python -m scripts.seed --reset
```

### Updating backend dependencies

Edit `backend/pyproject.toml` (or use `uv add`), then regenerate `requirements.txt`:

```bash
cd backend
uv lock
{
  echo '# Generated from uv.lock - do not edit by hand. Regenerate from backend/ after'
  echo '# changing dependencies (see "Updating backend dependencies" in README.md).'
  echo '--extra-index-url https://download.pytorch.org/whl/cpu'
  uv export -q --locked --no-dev --no-hashes --no-annotate --no-header
} > requirements.txt
```

## Current state

The repo skeleton, local Docker stack, CI, a FastAPI app with health endpoints, the full database schema with sample data, and a placeholder home page. There are no agents, data endpoints, Terraform resources or login yet.

## Roadmap

### Data

### AI Core

### API

### Personalization

### Evals

### Deploy

### Frontend

### Docs

## License

[MIT](LICENSE)
