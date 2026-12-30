# Odie

**Understand why the line moves — before you bet.**

## What is Odie

Odie is an AI-powered analyzer for football betting odds. Pick a match and a market (1X2, Over/Under 2.5 or BTTS) and Odie explains why the line moved, whether sharp money, public hype or news is behind it, and returns a verdict: **VALUE BET**, **TRAP — PASS**, **WAIT** or **NO SIGNAL**.

## Project status

All planned parts are built:

- **Backend:** FastAPI, a LangGraph pipeline, an MCP server, RAG with citations, a quant model, watchlist alerts, evals, tracing and security hardening
- **Frontend:** all pages of the web app, with React 19 and Mantine 7
- **Guides:** [deploying the API](docs/deploy.md), [deploying the frontend](docs/deploy-frontend.md) and [the runbook](docs/runbook.md)
- **CI:** five jobs for the backend, the frontend, Terraform, the evals and security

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
| `make tf-plan` / `make tf-apply` | Plans or creates the AWS resources in LocalStack |
| `make tf-verify` | Checks the AWS resources with `boto3` |
| `make tf-destroy` | Removes the AWS resources from LocalStack |
| `make ingest-all` | Deploys and runs odds ingestion, then copies the ticks to Postgres |
| `make quant-bootstrap` | Downloads match data, trains the quant model and uploads it |
| `make eval-quant` | Prints the quant model's metrics |
| `make run-graph` | Lists matches to analyze |
| `make run-graph-deep` / `make run-graph-quick` | Analyzes the first match; needs `GROQ_API_KEY` |
| `make dev-logs` | Follows the container logs |
| `make dev-down` | Stops the stack and keeps its data |
| `make clean` | Stops the stack, **deletes its data volumes** and clears tool caches |

If `make dev-up` reports `port is already allocated`, another program is using one of the ports below. Stop it and run the command again.

## Production deployment

The API runs as a Docker container on Google Cloud Run, with Neon for Postgres, Groq for the LLMs, Auth0 or Zitadel for sign-in and, optionally, Langfuse Cloud for tracing. GitHub Actions refreshes the board every 6 hours. At demo traffic, this stays within the free allowances, except for a few cents a month to store the image. Google Cloud needs a payment card.

**[The deployment guide](docs/deploy.md)** has every step. [The runbook](docs/runbook.md) covers what comes after, such as [incidents](docs/runbook.md#3-incident-response).

| Command | What it does |
| --- | --- |
| `make train-quant` | Trains the quant model again. The image contains it, so commit the two files |
| `make docker-build-backend` | Builds the production image locally |
| `make prod-readiness ARGS="--check-db --check-oidc"` | Checks the settings in the environment before a deployment |
| `make prod-seed` | Fills the board of the deployed API |
| `make prod-board-refresh` | The same, but first waits until the API is up |

- **Settings:** [`.env.production.example`](.env.production.example) lists and explains all of them. GitHub Actions needs the secrets `ODIE_API_URL` and `ODIE_INTERNAL_TOKEN`, which the last two commands also read.
- **Cold starts:** without requests the container stops, so the first request after a pause takes longer. `/api/v1/healthz` is a cheap way to wake it up.

## Frontend

The web app is a single-page app with Vite, React 19, TypeScript and Mantine 7, made for Vercel. It talks to the API on Cloud Run. Visitors can sign in with an account or try it as a guest.

```bash
cd frontend
cp .env.example .env
npm ci
npm run dev        # http://localhost:5173, passes /api on to http://localhost:8000
npm run test
npm run lint       # ESLint and Prettier; lint:fix repairs what it can
npm run typecheck
npm run build
```

The design comes from the "Odie web app" file in Figma, in a light and a dark version. Its colors and text sizes are in `src/theme/tokens.css` and `src/theme/global.css`.

| Page | Path | Open to |
| --- | --- | --- |
| Match board | `/dashboard` | Guests and users |
| Odds history, quick analysis, deep analysis | `/odds`, `/quick`, `/deep` | Guests and users |
| History, shared reports | `/history`, `/shared` | Guests and users |
| Bet slip check, claim check | `/bet-slip`, `/claim` | Guests and users |
| Watchlist, alerts, feedback, risk profile, calibration | `/watchlist`, `/feedback`, `/risk-profile`, `/calibration` | Users |
| Shared report, how it works, sign-in | `/report/:shareToken`, `/how-it-works`, `/login` | Everyone |

A deep analysis keeps running while you move between pages, and stops when the tab is closed. Controls that the API does not support yet, such as email alerts or quiet hours, are shown but switched off.

The bet slip check compares your own price with the best one and with Odie's estimate, and your stake with the bankroll in your risk profile. Selections of the same match can be checked for links. Odie only has its own estimate for the match result, so it gives no value or stake for the other markets.

Guests can check bets and claims, but the watchlist, alerts and feedback need an account.

With a deep analysis, you can record how likely you think the outcome is. Once the match is settled, the calibration page shows how close your estimates were, and how often you called Odie's verdicts right. The risk profile holds your bankroll, largest stake, bookmakers and leagues.

The pages work from 375 px up, with the keyboard, and with reduced motion.

The charts are plain SVG, and `react-markdown` shows the text of the reports.

**[The frontend deployment guide](docs/deploy-frontend.md)** explains how to put it on Vercel.

## AWS simulation (LocalStack + Terraform)

Odie's AWS pieces run on LocalStack, so the project uses real Terraform, IAM policies and `boto3` code without an AWS account or any cost. Terraform in `infra/terraform/` creates an S3 bucket for model artifacts, a DynamoDB table for odds ticks, an IAM role for the ingestion Lambda, an SSM parameter for the odds API key, a CloudWatch log group, and the ingestion Lambda with its EventBridge schedule.

You need [Terraform](https://developer.hashicorp.com/terraform/install) 1.9 or later (`winget install Hashicorp.Terraform` on Windows).

1. `make dev-up` starts Postgres, LocalStack and Keycloak.
2. `make tf-init && make tf-plan && make tf-apply` creates the resources.
3. `make tf-verify` checks each resource with `boto3` and prints 10 PASS lines, plus one for the [quant model](#quant-model) or SKIP if it is not uploaded yet.
4. `make tf-destroy` removes them.

The odds API key in LocalStack SSM is the placeholder `PLACEHOLDER_SET_ME`. Terraform never overwrites a later value, so you can set the real key at any time:

```bash
aws --endpoint-url=http://localhost:4566 ssm put-parameter --name /odie/local/odds_api_key --value "your-real-key" --type SecureString --overwrite
```

Without the AWS CLI, run the same command inside the container as `docker exec odie-localstack-1 awslocal ssm put-parameter ...`.

LocalStack loses its resources when the container restarts, while the Terraform state in `infra/terraform/` remembers them. Run `make tf-apply` again and Terraform recreates whatever is missing.

The `terraform` CI job runs the whole cycle on every push and pull request: fmt, init, validate, apply against a LocalStack service container, the verification script, the ingestion handler tests, then destroy.

## Odds ingestion

Odds are fetched along two paths that share the same code. Locally, a Lambda in LocalStack stores price changes in DynamoDB, and a script copies them to Postgres. In production, `ingest_to_postgres` will write straight to Postgres; the job that schedules it is not built yet.

With the stack running and the database migrated (`make dev-up`, `make db-migrate`, `make tf-init`):

```bash
make ingest-all      # everything below in one go

make tf-apply        # deploy the Lambda
make lambda-invoke   # run it; prints a JSON summary
make sync-ticks      # copy the ticks to Postgres
```

The first `make lambda-invoke` can take longer while Docker pulls the Lambda image. `make ingest-local` runs the same code without the Lambda runtime.

You don't need an API key: without one, ingestion generates synthetic matches that stay the same all day, so a second run writes nothing new. To use real odds from [The Odds API](https://the-odds-api.com), store a key in LocalStack and invoke the Lambda without `force_synthetic`:

```bash
docker exec $(docker compose ps -q localstack) awslocal ssm put-parameter --name /odie/local/odds_api_key --value "REAL_KEY" --type SecureString --overwrite
docker exec $(docker compose ps -q localstack) awslocal lambda invoke --function-name odie-fetch-odds /dev/stdout
```

On Windows, run `export MSYS_NO_PATHCONV=1` in Git Bash first, or it rewrites `/odie/...` into a Windows path.

To see the summary that each run logs:

```bash
docker exec $(docker compose ps -q localstack) awslocal logs filter-log-events --log-group-name /aws/lambda/odie-fetch-odds --filter-pattern mode --query 'events[].message' --output text
```

LocalStack stores only about 100 ticks a second, so a first live run with thousands of prices can hit the Lambda's 30-second limit. Ticks stored before that are kept; run it again to add the rest.

A live run costs 10 of the free plan's 500 monthly credits. The 15-minute schedule and `make lambda-invoke` always use synthetic data, so they never spend any.

## Quant model

Odie has a small XGBoost model that estimates home, draw and away probabilities from recent form and bookmaker odds. It is the numeric baseline for the agents. On the 2024/25 season it scores close to the bookmaker odds but does not beat them; [the results](docs/architecture.md#quant-baseline) are in the architecture notes.

With the stack running, the database migrated and Terraform applied (`make dev-up`, `make db-migrate`, `make tf-apply`):

```bash
make quant-bootstrap   # download the data, train, upload
make eval-quant        # print the metrics for 2024/25
```

The data comes from [football-data.co.uk](https://www.football-data.co.uk/), which is free and needs no key. The model is saved as JSON, not pickle, in `backend/data/models/` and uploaded to the `odie-models` bucket in LocalStack. The data is not committed. The model is, because [the production image](#production-deployment) contains it.

## LangGraph pipeline

Odie analyzes a match with a [LangGraph](https://langchain-ai.github.io/langgraph/) graph. The deep pipeline loads the odds and news, estimates probabilities with the quant model, classifies the movement, decides on a recommendation and writes the report. Quick mode replaces everything after loading with one short LLM call. If there is too little movement to explain, the graph stops early with NO SIGNAL and calls no LLM.

Five prompts in `backend/app/agents/prompts/` drive the LLM steps:

| Prompt | Task |
| --- | --- |
| `line_analyst.txt` | Classify the movement as sharp, public, news, trap, reverse or none |
| `claim_analyst.txt` | Explain whether a user's claim is already in the price, which is computed in code |
| `risk_manager.txt` | Explain the recommendation, which is computed in code |
| `synthesizer.txt` | Write the report with a bull and a bear case |
| `quick_verdict.txt` | Give a short first opinion in quick mode |

Create a free key at [console.groq.com](https://console.groq.com/keys) and set `GROQ_API_KEY` in `backend/.env`. With Postgres running and seeded (`make dev-up`, `make db-bootstrap`):

```bash
make run-graph         # list 10 matches
make run-graph-deep    # full analysis of the first one
make run-graph-quick   # short version
```

To pick the match and the selection yourself:

```bash
cd backend
uv run python -m scripts.run_graph --match-id <id> --selection 1x2_away --stream

# With a bet that you are considering
uv run python -m scripts.run_graph --match-id <id> --selection 1x2_home --bet-odds 1.90 --bet-stake 10 --json

# With something that you have heard
uv run python -m scripts.run_graph --match-id <id> --selection 1x2_home --claim "the striker is out" --json
```

The tests need no key. [The architecture notes](docs/architecture.md#langgraph-state-machine) describe the nodes, the routing and how the numbers are computed.

## MCP tool server

The graph reads matches, odds, news, team form and past movements through a [Model Context Protocol](https://modelcontextprotocol.io) server with 7 tools. `run_graph.py` starts and stops the server by itself. To try the tools directly, with Postgres running and seeded:

```bash
make mcp-inspect-list
make mcp-inspect-call tool=get_match_info args='{"match_id":"<id>"}'
make run-graph-mcp   # full analysis, same as run-graph-deep
```

`make run-graph` lists match IDs. Other MCP clients can start the server with `python -m scripts.mcp_entrypoint`, for example the MCP Inspector:

```bash
cd backend
npx @modelcontextprotocol/inspector uv run python -m scripts.mcp_entrypoint
```

[The architecture notes](docs/architecture.md#mcp-tool-server) describe the tools, the client and the error handling.

## RAG pipeline

Before the LLM explains a movement, Odie searches for similar past movements and for news about other matches in the league. It builds a query from the odds and the news, searches with pgvector, drops weak matches and reranks the rest with a cross-encoder. The LLM cites what it uses, and citations of items that do not exist are removed.

The search needs real embeddings. The fast ones from `make db-bootstrap` only match identical text and find almost nothing. To switch, set `EMBEDDING_FAST=false` in `backend/.env` and seed again, which **deletes all data** in the local database:

```bash
cd backend
uv run python -m scripts.seed --reset
```

If the setting and the data do not match, the MCP server prints an "embedding mode mismatch" warning.

The first run downloads two models (about 90 MB and 80 MB) to `~/.cache/huggingface`. Set `RAG_RERANK_ENABLED=false` to skip the second one, which makes local runs faster.

[The architecture notes](docs/architecture.md#rag-pipeline-pgvector) describe the queries, the ranking and the citations.

## Evaluation

There are two levels. The deterministic evals check the rules that decide without an LLM: verdicts, risk appetite, bet slips, Kelly stakes, correlations, claims, guardrails and the routing of the graph. They need no database, network or key, and CI runs them in a job of their own, `evals`. The LLM evals run the real graph on 4 scenarios, and a judge model grades the texts. They cost tokens, so they only run with `RUN_LLM_EVAL=1` and a `GROQ_API_KEY`, and never in CI.

```bash
make evals                  # deterministic evals with pytest
make evals-report           # the same as a table
make evals-llm              # also grades real answers; needs GROQ_API_KEY
make build-eval-dataset     # regenerates backend/evals/full_eval_dataset.json
make evals-write-baseline   # saves the results to backend/evals/baseline_scores.json
```

Current deterministic pass rate: 31/31.

`tests/evals/test_regression.py` compares every run with the committed baseline. It fails if a scenario that passed before now fails, or if the pass rate drops by more than `EVAL_REGRESSION_MAX_DROP` (0.05). Write and commit a new baseline after changing the scenarios.

For latency, tokens and estimated cost per scenario, run `uv run python -m scripts.run_evals --with-llm` in `backend/`. [The architecture notes](docs/architecture.md#full-pipeline-evaluation) describe the scenarios and the metrics.

### Retrieval

The evals measure whether the search finds the right items (hit@k and precision) and whether the line analyst's reasoning stays true to its context (faithfulness, graded by an LLM). With real embeddings in the database:

```bash
make eval-rag       # retrieval only, no LLM
make eval-rag-llm   # also grades the answers; needs GROQ_API_KEY
```

The dataset is `backend/evals/rag_dataset.json`. Rebuild it with `make build-rag-dataset` after changing the seed data.

Retrieval on the seed data: 70% of the related news is correct (random picks: 15%), but only 12% of the precedents (random picks: 17%). [The architecture notes](docs/architecture.md#rag-evaluation) explain why.

Answer quality: <!-- REPLACE WITH RESULTS -->

CI checks the citations with a fake LLM. `RUN_RAG_EVAL=1 make backend-test` also grades 3 real answers.

## Security

Several layers protect the API: sign-in with OIDC or short-lived guest tokens, rate limits, checks of users' claims by patterns and optionally by an LLM, security headers, and an AWS role that only reaches what it needs. Odie places no bets and moves no money. It stores no names, emails or payment data, but it does store what users enter: profile, bets, claims and estimates.

```bash
make security-scan   # routes, headers, settings, IAM and secrets in the source; no database or network
```

| Setting | Default | |
| --- | --- | --- |
| `GUARDRAILS_ENABLED` | `true` | Checks claims and reports with patterns |
| `GUARDRAILS_LLM_CLASSIFIER_ENABLED` | `false` | Also checks claims with a small LLM, for two short calls per analysis with a claim |

With `APP_ENV=production`, the API does not start with default or short secrets, `DEV_AUTH_BYPASS_USER`, CORS for any site, a database other than PostgreSQL, guest tokens that last more than 24 hours, more than 100 guest tokens per hour and IP address, or guardrails turned off.

In CI, the `security` job looks for secrets with gitleaks and for vulnerable dependencies with pip-audit, which only informs.

[The runbook](docs/runbook.md) covers changing secrets, incidents, personal data, tuning the guardrails and human approval. [The architecture notes](docs/architecture.md#security-oidc--guardrails) explain how it works.

## Observability

Each analysis becomes one [Langfuse](https://langfuse.com) trace with a span per graph node, a generation per LLM call with prompt, tokens and latency, and a span per MCP tool call. The trace ID is the analysis ID without its dashes. Answers to "was this useful?" and "was it right?" are added as scores.

```bash
make observability-up   # http://localhost:3000, admin@odie.local / odie-langfuse-dev
make langfuse-smoke     # checks the keys and sends a test trace
```

The keys in `.env.example` already fit the local server. Without Langfuse, Odie works the same: traces are sent in the background, and failures are only logged. Set `LANGFUSE_ENABLED=false` to avoid those log lines. For production, use the free tier of [Langfuse Cloud](https://cloud.langfuse.com) and set `LANGFUSE_HOST` and its keys as secrets.

Prompts are part of the trace, including what the user typed as a claim and the bet. User IDs are removed.

Tokens and estimated cost are counted without Langfuse too. They are saved in `analyses.token_cost` and `report_json.meta.usage`, and logged in one line per analysis:

```text
INFO odie.analysis <request_id> <analysis_id> analysis_id=… verdict=WAIT latency_ms=9732 input_tokens=3000 output_tokens=300 cost_usd=0.001203 langfuse_trace_id=…
```

[How it works, settings and limits](docs/architecture.md#observability-langfuse)

## API

`make backend-dev` starts the API at <http://localhost:8000>. The interactive docs are at [/docs](http://localhost:8000/docs).

Every request needs a token, except health checks, new guest tokens and share links:

- **Guest:** `POST /api/v1/guest-token`, valid for 2 hours. Guests get 3 quick and 1 deep analysis per hour.
- **Keycloak:** an access token of the client `odie-web`, as the web app will get at sign-in.
- **Local development:** set `DEV_AUTH_BYPASS_USER=devuser` in `backend/.env` and restart. Requests without a token then act as that user.

```bash
TOKEN=$(curl -s -X POST localhost:8000/api/v1/guest-token | sed 's/.*"access_token":"\([^"]*\)".*/\1/')

curl -H "Authorization: Bearer $TOKEN" "localhost:8000/api/v1/matches?limit=5"

# Put in the `id` of a match. This runs for a while and answers with JSON.
curl -X POST localhost:8000/api/v1/analyze \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"match_id": "<id>", "selection": "1x2_home", "depth_mode": "quick"}'

# The same as a stream of events
curl -N -X POST localhost:8000/api/v1/analyze/stream \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"match_id": "<id>", "selection": "1x2_home", "depth_mode": "deep"}'
```

| Endpoint | Purpose |
| --- | --- |
| `GET /matches`, `/matches/{id}`, `/matches/{id}/odds` | Matches and odds |
| `GET /board` | The next matches with their latest analysis |
| `POST /analyze`, `/analyze/stream` | Run an analysis, optionally of [your own bet](#bet-slip) or [something you heard](#claim-check), or with [your own estimate](#feedback-gut-check--calibration) |
| `GET /analyses`, `/analyses/{id}`, `/analyses/share/{token}` | Saved analyses |
| `POST /analyses/{id}/share`, `DELETE /analyses/{id}` | New share link, delete (signed-in owner) |
| `POST /analyses/{id}/feedback` | Save feedback: `useful`, `verdict_right`, `note` (signed-in) |
| `GET /analyses/{id}/feedback` | Your feedback on an analysis, or null (signed-in) |
| `DELETE /analyses/{id}/feedback` | Delete your feedback; can be repeated (signed-in) |
| `POST /guest-token`, `GET /me` | Tokens |
| `GET /me/profile` | Profile, or the defaults if none was saved (signed-in) |
| `PUT /me/profile` | Replace the profile (signed-in) |
| `DELETE /me/profile` | Delete the profile; analyses are kept (signed-in) |
| `GET /me/calibration` | Your estimates compared with the results, and your feedback counts (signed-in) |
| `GET /me/reliability` | How often you rated verdicts as right; `group_by=league` or `market` (signed-in) |
| `GET /watchlist` | Watched markets with current odds and the latest verdict (signed-in) |
| `POST /watchlist` | Watch a market of a match (signed-in) |
| `PATCH /watchlist/{id}` | Change `threshold_pct` or `alert_on_verdict` (signed-in) |
| `DELETE /watchlist/{id}` | Stop watching; notifications are kept (signed-in) |
| `GET /notifications` | Notifications, newest first; `read`, `limit` and `offset` (signed-in) |
| `POST /notifications/{id}/read`, `/notifications/read-all` | Mark one or all as read (signed-in) |
| `DELETE /notifications/{id}` | Delete one (signed-in) |
| `POST /internal/ingest` | Fetch odds, for scheduled jobs (`X-Internal-Token`) |
| `POST /internal/refresh-board` | Refresh the board and send [alerts](#watchlist--alerts), for scheduled jobs (`X-Internal-Token`) |
| `POST /internal/settle-estimates` | Save the results for users' estimates, for scheduled jobs (`X-Internal-Token`) |

Analyses need `GROQ_API_KEY`; without it, reports have no text from the LLM.

The architecture notes describe [the event stream](docs/architecture.md#request--sse-flow) and [security](docs/architecture.md#security-oidc--guardrails).

### Profile & preferences

A signed-in user can save a risk appetite: `conservative`, `balanced` or `aggressive`. It sets [how much value a deep analysis must find](docs/architecture.md#appetite-driven-risk-thresholds) before it says VALUE. Guests and users without a profile get `balanced`, and quick mode does not use the profile. The bankroll band and the maximum exposure are used for the [bet slip](#bet-slip). Bookmakers, leagues and default depth are only stored so far, for later features.

```bash
# With DEV_AUTH_BYPASS_USER set. Otherwise add -H "Authorization: Bearer <access token>".
curl -X PUT localhost:8000/api/v1/me/profile -H "Content-Type: application/json" \
  -d '{"risk_appetite": "conservative", "books": ["Pinnacle"], "max_exposure_pct": 0.01}'
```

`PUT` accepts a partial body, but replaces the whole profile: fields that you leave out go back to their defaults.

## Bet slip

Tell Odie which bet you are considering, and a deep analysis judges it at your odds. It computes the expected value, how much value you lose against the best current price, whether your stake is too high for your [profile](#profile--preferences), and a suggested stake that fits your risk appetite. The report only mentions the stake if the verdict is VALUE. The numbers are [computed in code](docs/architecture.md#portfolio-risk-bet-slip), not by the LLM.

```bash
curl -X POST http://localhost:8000/api/v1/analyze \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "match_id": "<uuid>",
    "selection": "1x2_home",
    "depth_mode": "deep",
    "bet_context": {
      "user_odds": 1.90,
      "stake": 10,
      "bet_type": "single"
    }
  }'
```

For a bet with several legs, send `"bet_type": "multi"` and, for example, `"legs": [{"selection": "btts_yes"}]`. Odie then reports legs that influence each other or cannot all win. The verdict covers only the main selection, because the value of the whole bet would need an analysis of every leg. Add a `match_id` to a leg from another match.

A bet needs `"depth_mode": "deep"`; with `quick` the answer is a 422. All numbers are in `report.meta.portfolio_assessment` of the saved analysis (`GET /analyses/{id}`). If the odds hardly moved, the analysis ends with NO SIGNAL and the bet is not assessed.

## Claim check

Tell Odie something that you have heard, such as "I heard Chelsea's striker is out", and it checks whether the odds already reflect it. It searches the news about the match for similar stories and compares the time of the best match with the first significant move of the line. The answer is one of:

- `already_priced_in`: the line moved within 24 hours of the news.
- `partially_priced_in`: the line moved a little.
- `not_priced_in`: the news is recent and the line has not moved yet.
- `no_evidence`: there is no similar news about this match, or it does not fit the movement in time.

```bash
curl -X POST http://localhost:8000/api/v1/analyze \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "match_id": "<uuid>",
    "selection": "1x2_home",
    "depth_mode": "deep",
    "user_claim": "I heard the away striker is out injured"
  }'
```

The report gets a section "About your claim". The details are in `report.meta.claim_analysis` of the saved analysis (`GET /analyses/{id}`): `status`, `reasoning`, `gap_minutes`, `move_pct`, `matched_news` and `evidence`. The check is information only and does not change the verdict. [How it works and its limits](docs/architecture.md#claim-check-users-claim), for example that similar wording does not always mean the same story.

Claims need `"depth_mode": "deep"`; with `quick` the answer is a 422. Details such as the type of injury help to find the right news.

## Watchlist & alerts

Signed-in users can watch a market of a match. A scheduled job fetches new odds every 6 hours, analyzes the next matches for the board, and leaves an in-app notification when the price has moved by at least your threshold since the opening, or when the verdict has changed.

```bash
# With DEV_AUTH_BYPASS_USER set. Otherwise add -H "Authorization: Bearer <access token>".
# A threshold of 0.05 is a move of 5%.
curl -X POST http://localhost:8000/api/v1/watchlist \
  -H "Content-Type: application/json" \
  -d '{"match_id": "<uuid>", "market": "1x2_home", "threshold_pct": 0.05, "alert_on_verdict": true}'

curl "http://localhost:8000/api/v1/notifications?read=false"
```

- A refresh covers at most 8 matches that start within 24 hours, watched ones first. A match further away gets no alerts until then.
- You get at most one alert per watched market and refresh. A movement alert comes again only after the price has moved by your threshold once more.

[All rules and their limits](docs/architecture.md#watchlist--notifications)

**Run it locally** against a running API, without fetching new odds. It needs `GROQ_API_KEY` in the API and makes 3 LLM calls per analyzed market:

```bash
make refresh-board-local
```

**Schedule it:** [`refresh-board.yml`](.github/workflows/refresh-board.yml) runs every 6 hours, or by hand from the Actions tab. It needs two repository secrets, see [the deployment guide](docs/deploy.md#9-the-board-and-its-schedule). Without them every scheduled run fails. Until the API is deployed, you can disable the workflow in the Actions tab.

## Feedback, gut-check & calibration

Signed-in users can rate an analysis: was it useful, was the verdict right, and an optional note. They can also send their own probability with a deep analysis, for example 0.65 for "I think they win 65% of the time". Once the match has a result, Odie shows how good these estimates are: of all the times you said about 70%, how often did it happen? It also shows how often you rated Odie's verdicts as right, per league or market.

```bash
# With DEV_AUTH_BYPASS_USER set, you can leave the token out.
curl -X POST http://localhost:8000/api/v1/analyses/<analysis_id>/feedback \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"useful": true, "verdict_right": true, "note": "clear and well reasoned"}'

curl -X POST http://localhost:8000/api/v1/analyze \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"match_id": "<uuid>", "selection": "1x2_home", "depth_mode": "deep", "user_estimate": 0.65}'

curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/me/calibration
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8000/api/v1/me/reliability?group_by=market"
```

- Sending feedback again replaces all of it, so always send every field that you want to keep.
- An estimate needs `"depth_mode": "deep"`; with `quick` the answer is a 422. It does not change the verdict.
- Results are not fetched yet. Until a scheduled job does that, save them with the internal endpoint. Send the result of the analyzed market: `home`, `draw`, `away`, `over`, `under`, `yes` or `no`. Repeating a request is safe, but a saved result cannot be corrected through the API.

```bash
curl -X POST http://localhost:8000/api/v1/internal/settle-estimates \
  -H "X-Internal-Token: <INTERNAL_API_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"settlements": [{"analysis_id": "<analysis_id>", "actual_outcome": "home"}]}'
```

[The math, access rules and limits](docs/architecture.md#feedback-gut-check--calibration)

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

Langfuse is not started by default, because it needs 6 containers and about 1.5 GB of memory when idle (Langfuse recommends 16 GB for real loads). Start and stop it with:

```bash
make observability-up
make observability-down   # keeps the data
```

The first start creates the user, the project and the API keys from `.env.example`. If the project is missing, sign in at <http://localhost:3000>, create an organization and a project, generate keys under **Settings → API Keys**, and put them in `.env` and `backend/.env`.

The server is Langfuse v4 and the Python SDK is v5, which needs a server from v4.59 on. If you ran the older Langfuse v2 stack, its data is still in the Docker volume `odie_langfuse_pgdata`, which is no longer used. The new stack starts empty.

### Keycloak

The `odie` realm is imported when the container starts. If it is missing, run `bash scripts/seed-keycloak.sh`, which is safe to run more than once. It leaves an existing realm alone, so after a change to `infra/keycloak/realm-export.json` recreate the container with `docker compose up -d --force-recreate keycloak`.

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

The repo skeleton, local Docker stack, CI, the full database schema with sample data, the AWS resources in LocalStack via Terraform, odds ingestion, the quant model, the agent graph with a command line runner, the MCP server it reads its data through, retrieval with citations and its evals, evals of the whole pipeline with a baseline, tracing with Langfuse and cost tracking, security checks with a runbook, a production image with a deployment guide, the HTTP API with guest access, event streams, saved analyses, risk profiles, bet slips, claim checks and a watchlist with alerts, and a placeholder home page. The web app does not use the API yet and has no login.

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
