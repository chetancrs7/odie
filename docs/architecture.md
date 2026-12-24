# Odie architecture

> Placeholder: each section below will be filled in by the branch that builds it.

## System overview

## LangGraph state machine

The graph takes a match and a selection (for example `1x2_home`) and explains why its odds moved. The code is in `backend/app/agents/`; `run_graph(new_state(...))` runs it.

```text
                 START
                   |
           load_user_context
                   |
              data_hunter
                   |
     +-------------+--------------+
     | too little  | quick        | deep
     v             v              v
 no_signal   quick_verdict      quant
     |             |              |
     |             |         line_analyst
     |             |              |
     |             |       [claim_analyst]     only with a user claim
     |             |              |
     |             |      [portfolio_risk]     only with a bet
     |             |              |
     |             |         risk_manager
     |             |              |
     |             |         synthesizer
     |             |              |
     +-------------+--------------+
                   |
                  END
```

### Nodes

| Node | Input | Output | LLM |
| --- | --- | --- | --- |
| `load_user_context` | `user_id` | `user_profile`; `None` for guests, defaults for unknown users | No |
| `data_hunter` | `match_id`, `selection` | `match_info`, `odds_history`, `market_context_ticks`, `news_items` | No |
| `quant` | Match, current odds, `team_form` | `quant_baseline` | No (XGBoost) |
| `line_analyst` | Odds, news, quant baseline | `movement_analysis` | Deep |
| `claim_analyst` | `user_claim` | `claim_analysis`; a stub for now | No |
| `portfolio_risk` | `bet_context` | `portfolio_assessment`; a stub for now | No |
| `risk_manager` | Quant baseline, movement analysis, best current price | `risk_assessment` | Decision in code, explanation by the deep LLM |
| `synthesizer` | Everything above | `final_report` | Numbers and citations in code, text by the deep LLM |
| `quick_verdict` | Odds | `final_report` with `quick_mode_note` | Quick |
| `no_signal` | Odds, errors | `final_report` | No |

### Routing

| After | Condition, checked in this order | Next |
| --- | --- | --- |
| `data_hunter` | Fewer than 2 ticks, or movement below 2% | `no_signal` |
| | `depth_mode` is `quick` | `quick_verdict` |
| | Otherwise | `quant` |
| `line_analyst` | There is a `user_claim` | `claim_analyst` |
| | There is a `bet_context` | `portfolio_risk` |
| | Otherwise | `risk_manager` |
| `claim_analyst` | There is a `bet_context` | `portfolio_risk` |
| | Otherwise | `risk_manager` |

`MOVEMENT_MIN_TICKS` and `MOVEMENT_NO_SIGNAL_THRESHOLD` set the two limits. A failed query also ends in `no_signal`, because it leaves no ticks.

### Quick and deep mode

| | Quick | Deep |
| --- | --- | --- |
| LLM calls | 1, `openai/gpt-oss-20b` | 3, `openai/gpt-oss-120b` |
| Probability | The market's own, from the odds | The quant model |
| News, citations, bull and bear case | No | Yes |
| Verdict | Chosen by the LLM; VALUE needs an expected value above 2% | Chosen by the rules below |

Quick mode compares the market's own probability with its best price, so it will rarely report VALUE.

### How the numbers are computed

- **Movement:** `(max - min) / min` for each bookmaker separately, and the largest one counts. Bookmakers have different margins, so comparing one with another would make a flat line look like a movement.
- **Best price:** the highest of the bookmakers' latest prices. Older prices are no longer on offer. If the user states their own odds, those are used instead.
- **Selection probability:** from the quant model for 1X2, and from the odds without the bookmaker margin for Over/Under and BTTS, which the model does not cover. If one of the three 1X2 prices is missing, the odds are used there too.
- **Expected value:** `(probability * price - 1) * 100`.

`risk_manager` applies the first rule that matches:

| Condition | Recommendation |
| --- | --- |
| Type is `none`, or movement confidence below 0.4 | `NO_SIGNAL` |
| Type is `trap` with confidence above 0.7 | `TRAP_PASS` |
| Expected value above 2% and confidence above 0.6 | `VALUE` |
| Expected value within 2% of zero, and not a trap | `WAIT` |
| Anything else | `TRAP_PASS` |

The LLM only explains the result: its own verdict, confidence, expected value and citations are overwritten.

A VALUE verdict depends on the quant model's probability, and that model [does not beat the odds on average](#results-on-202425). Treat VALUE as "worth a closer look", not as an edge.

### What confidence means

- In `movement_analysis`, it is how sure the LLM is of the movement type.
- In `risk_assessment` and `final_report`, it is `0.6 * movement confidence + 0.4 * min(1, |expected value| / 5)`, or the LLM's own value in quick mode.

It is never the chance that the bet wins.

### State

| Field | Set by | Content |
| --- | --- | --- |
| `match_id`, `selection`, `depth_mode`, `user_id`, `user_claim`, `bet_context` | Caller | The request |
| `user_profile` | `load_user_context` | Betting preferences |
| `match_info`, `odds_history`, `market_context_ticks`, `news_items` | `data_hunter` | Results of the MCP tools; ticks are oldest first, news newest first |
| `precedents` | `line_analyst` | Similar past movements, often none; see [Precedent search](#precedent-search) |
| `quant_baseline` | `quant` | 1X2 probabilities, `selection_prob`, `favorite`, `is_fallback`, `model_version` |
| `movement_analysis`, `claim_analysis`, `portfolio_assessment`, `risk_assessment`, `final_report` | The node of that step | Dumps of the models in `schemas.py` |
| `trace` | Every node | Node, start time, duration, summary and status |
| `errors` | Any node | One message per failure |

For Over/Under and BTTS, `quant_baseline` holds 0.333 for home, draw and away, which means "not applicable". Only `selection_prob` counts there.

### Errors

A node never raises. It adds a message to `errors`, marks its trace entry as `error` and returns a fallback, so every run ends with a `final_report`:

| Failure | Result |
| --- | --- |
| Match not found, or MCP server or database unreachable | `NO_SIGNAL`, "Upstream error." |
| `quant` cannot load the team form | Neutral form for both teams |
| `line_analyst` cannot search precedents | The analysis runs without them |
| `line_analyst` gets no answer | Movement type `none`, which leads to `NO_SIGNAL` |
| `risk_manager` gets no answer | The computed recommendation without an explanation |
| `synthesizer` gets no answer | The computed verdict without a narrative |

### Where later branches plug in

- `line_analyst._search_precedents` gets better queries and reranking in `feat/rag`.
- `claim_analyst` and `portfolio_risk` get their logic in phase 5.

### How to run

| Command | What it does |
| --- | --- |
| `make run-graph` | Lists 10 matches with their IDs |
| `make run-graph-deep` / `make run-graph-quick` | Analyzes the home win of the first match |
| `make run-graph-json` | The same as deep, as JSON |

`python -m scripts.run_graph --help` shows the other options, such as `--claim`, `--bet-odds` and `--stream`.

## MCP tool server

The graph reads its data through a [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server instead of querying Postgres itself. The nodes decide what to do with the data, and the server alone knows how it is stored. Because the protocol is a standard, other MCP clients can use the same tools, and the server could later run elsewhere or be written in another language without changes to the nodes.

```text
[LangGraph node] -> [OdyxMCPClient] -> (JSON-RPC over stdio) -> [FastMCP server process] -> [Postgres]
```

### Tools

| Tool | Purpose | Data source | Used by | Returns |
| --- | --- | --- | --- | --- |
| `get_match_info` | Teams, league, kickoff and status | `matches` | `data_hunter` | Object; fails if the match does not exist |
| `get_odds_history` | Odds of one selection | `odds_ticks` | `data_hunter` | List, oldest first |
| `get_market_context_ticks` | Odds of all selections in a market | `odds_ticks` | `data_hunter` | List, oldest first |
| `get_team_news` | News about a match | `news_items` | `data_hunter` | List, newest first |
| `get_team_form` | Averages over a team's last 5 matches | `team_form` | `quant` | Object with `found` |
| `search_precedents` | Similar past movements | `precedents` (pgvector) | `line_analyst` | List, most similar first |

The tools in `backend/app/mcp_server/server.py` are plain functions, so tests call them directly. Each call opens its own database session and returns only JSON types.

The two odds tools return the newest `limit` ticks, 50 by default. `data_hunter` asks for 2,000, because movement and opening prices need the whole history.

`load_user_context` still reads `user_profiles` directly, and the quant model runs in the graph's process.

### Client lifecycle

`OdyxMCPClient` starts the server as a subprocess and keeps one session open until it is closed. There are two ways to use it:

- **Shared client:** call `init_mcp_client()` once, let the nodes call `get_mcp_client()`, and call `close_mcp_client()` at the end. `run_graph.py` does this.
- **Context manager:** `async with OdyxMCPClient() as client:` for a client of your own, as in `inspect_mcp.py`.

Open and close the client in the same asyncio task, which the SDK requires.

The client uses the `mcp` SDK directly. `MultiServerMCPClient` from `langchain-mcp-adapters` opens a session for every call by default, which would start a new server process each time and take several seconds. The adapter stays installed for a later phase, in which an LLM may choose the tools.

On stdio, stdout belongs to the protocol. Server code must print to stderr only.

### Precedent search

`line_analyst` searches for past movements in the same league that resemble the current one. It ignores results with a similarity below `PRECEDENT_MIN_SIMILARITY` (0.3), and the LLM can cite the rest as `precedent:N`.

`EMBEDDING_FAST` must match how the precedents were seeded:

| Seeded with | Setting | Effect |
| --- | --- | --- |
| `make db-seed-fast` or `make db-bootstrap` | `EMBEDDING_FAST=true` (default) | Hash embeddings only match identical text, so the line analyst almost never gets a precedent |
| `make db-seed` | `EMBEDDING_FAST=false` | Real embeddings; related precedents score about 0.4 to 0.5 |

If the best similarity is below 0.1, the server prints a warning, because the two may not match. With hash embeddings this is common and harmless.

With real embeddings, the first search of a server process also loads the model, which took over 20 seconds in a test. Every run of `run_graph.py` starts a new process and pays this again.

The search is a plain pgvector query for now. `feat/rag` will improve the query, add reranking and evaluate the results with Ragas.

### Errors

A failed call raises an error in the node, which records it in `errors` and is not retried. Without a match or odds, the graph ends in `no_signal`. Without team form or precedents, it goes on. The [error table](#errors) above lists all cases.

`MCP_SERVER_ENABLED=false` and the `--no-mcp` flag of `run_graph.py` skip the server, so every run ends in `NO_SIGNAL`. They are for testing the error path; the nodes have no other way to load data.

### How to run

With Postgres running and seeded:

```bash
make mcp-inspect-list   # the 6 tools
make mcp-inspect-call tool=get_match_info args='{"match_id":"<id>"}'
make run-graph-mcp      # full analysis; same as run-graph-deep
make mcp-run            # only the server, for another MCP client
```

`RUN_MCP_TESTS=1 make backend-test` also runs the test that starts the real server.

## RAG pipeline (pgvector)

## AWS simulation (LocalStack + Terraform)

Odie runs its AWS building blocks on [LocalStack](https://www.localstack.io/), a local emulator of the AWS APIs. The project can then show real Terraform, least-privilege IAM and `boto3` code at zero cost and without an AWS account. The Terraform in `infra/terraform/` targets LocalStack through the provider's `endpoints` block, uses LocalStack's dummy `test` credentials and keeps its state locally. A real deployment would use an S3 backend with DynamoDB locking.

| Resource type | Terraform resource | Purpose in Odie | Used in later phases |
| --- | --- | --- | --- |
| S3 bucket | `aws_s3_bucket.models` (`odie-models`) | Model artifacts; versioned, AES256-encrypted, all public access blocked | The ingestion Lambda loads the trained scorer from it |
| DynamoDB table | `aws_dynamodb_table.odds_ticks` (`odie-odds-ticks`) | Raw odds ticks keyed by `match_id` and `tick_key`, with TTL on `expires_at` and the `market_time_idx` GSI | The Lambda writes every fetched tick here |
| IAM role and inline policy | `aws_iam_role.lambda_ingest`, `aws_iam_role_policy.lambda_ingest` | Execution role with write and query access to the table, read access to the bucket's objects, the one SSM parameter and the one log group | Used by the ingestion Lambda |
| SSM parameter | `aws_ssm_parameter.odds_api_key` (`/odie/<env>/odds_api_key`) | SecureString holding the odds API key; Terraform never overwrites a manually set value | The Lambda reads the key at runtime |
| CloudWatch log group | `aws_cloudwatch_log_group.lambda_fetch_odds` (`/aws/lambda/odie-fetch-odds`) | Lambda logs with 14-day retention | Receives the Lambda's logs |
| EventBridge rule | `aws_cloudwatch_event_rule.fetch_odds` (`odie-fetch-odds`) | `rate(15 minutes)` schedule | Invokes the ingestion Lambda |
| Lambda function, permission and event target | `aws_lambda_function.fetch_odds`, `aws_lambda_permission.allow_eventbridge`, `aws_cloudwatch_event_target.fetch_odds` | Fetches odds and stores price changes; see [Ingestion pipeline](#ingestion-pipeline) | Feeds the odds history that the agents analyze |

Terraform also manages three S3 bucket settings (versioning, encryption, public access block) as separate resources.

### What's simulated and what isn't

LocalStack covers S3, DynamoDB, IAM, SSM, EventBridge, Lambda and CloudWatch Logs. LocalStack does not enforce IAM policies by default, so the policy documents least privilege rather than proving it. There is no Bedrock, because Odie uses Groq's free tier for LLM calls, and no VPC, which the free-tier design doesn't need. The free LocalStack image keeps nothing across restarts, so run `make tf-apply` again after one.

### How to run

| Command | What it does |
| --- | --- |
| `make dev-up` | Starts Postgres, LocalStack and Keycloak |
| `make tf-init` | Downloads the providers; run it again when `versions.tf` changes |
| `make tf-fmt` / `make tf-validate` | Formats and validates the configuration |
| `make tf-plan` | Saves a plan to `infra/terraform/tfplan` |
| `make tf-apply` | Applies the saved plan, or plans and applies afresh |
| `make tf-verify` | Runs `backend/scripts/verify_aws_resources.py`: 11 checks, including S3 and DynamoDB round trips; the model check is skipped until a model is uploaded |
| `make tf-destroy` | Removes every resource |

The `terraform` CI job runs fmt, init, validate, apply, verify, the handler tests and destroy against a LocalStack service container.

## Ingestion pipeline

Odds reach Postgres along one of two paths that share the same fetch and transform code.

```text
Local (AWS simulation)

  EventBridge rule --> Lambda (handler.py + ingest_core.py) --> DynamoDB
  every 15 minutes        ^                                        |
                          |                      sync_ticks_to_postgres.py
              The Odds API or synthetic ticks                      |
                                                                   v
                                                                Postgres

Production (free tier; the scheduled job is not built yet)

  GitHub Actions cron --> ingest_to_postgres --> Neon Postgres
                                 ^
                                 |
                     The Odds API or synthetic ticks
```

| File | Role | Used by |
| --- | --- | --- |
| `backend/app/services/ingest_core.py` | Fetches, transforms and generates odds, and writes them to DynamoDB; standard library and `boto3` only | Lambda and app |
| `backend/lambda/fetch_odds/handler.py` | Lambda entry point | Lambda |
| `infra/terraform/lambda.tf` | Zips both files, deploys the function and connects the schedule | Lambda |
| `backend/app/services/odds_ingest.py` | Writes matches and ticks to Postgres | App and sync script |
| `backend/scripts/sync_ticks_to_postgres.py` | Copies ticks from DynamoDB to Postgres | Local development |
| `backend/scripts/run_ingest_local.py` | Runs the handler without the Lambda runtime | Local development |

### Transform

| The Odds API market | Outcome | Odie market |
| --- | --- | --- |
| `h2h` | home team / `Draw` / away team | `1x2_home` / `1x2_draw` / `1x2_away` |
| `totals`, point 2.5 only | `Over` / `Under` | `ou25_over` / `ou25_under` |
| `btts` | `Yes` / `No` | `btts_yes` / `btts_no` |

`btts` is mapped but not requested. The Odds API offers it only one event at a time, which costs extra credits per match.

A match has the same ID in both stores: `uuid5(NAMESPACE_URL, "odds_api:<event id>")`.

### Idempotency

- **DynamoDB:** a tick is written only if its price differs from the latest one for that match, market and bookmaker. The writer reads a match's history newest first, 20 items at a time, until it finds that price. The first tick is marked `is_opening`; ticks within 5 minutes of kickoff, or after it, are marked `is_closing`.
- **Postgres:** `ingest_to_postgres` applies the same rule. In addition, a unique constraint on match, market, bookmaker and timestamp with `ON CONFLICT DO NOTHING` makes repeated syncs harmless. Matches are upserted by `external_id`.

### Synthetic fallback

Without a usable API key, or when the API fails, ingestion generates synthetic matches and prices. This keeps CI free, allows offline development and protects the API quota. Match IDs and prices depend only on the date, so repeated runs on one day write nothing new. The summary shows `"mode": "synthetic"`, and `errors` holds the reason if a live call failed. Set `ODDS_USE_SYNTHETIC_FALLBACK=false` to report the error without generating data.

A live run costs one credit per league, region and market: 10 with the defaults, out of 500 a month on the free plan. The EventBridge target therefore always sends `{"force_synthetic": true}`. Invoke the Lambda without it for live odds.

### How to run

| Command | What it does |
| --- | --- |
| `make ingest-all` | Applies Terraform, invokes the Lambda and syncs to Postgres |
| `make lambda-invoke` | Invokes the Lambda in LocalStack with synthetic data |
| `make sync-ticks` | Copies ticks from DynamoDB to Postgres |
| `make ingest-local` | Runs the handler without the Lambda runtime |

## Quant baseline

The quant model gives baseline home, draw and away probabilities for a match, from team form and bookmaker odds. It is an XGBoost classifier trained offline on free data from [football-data.co.uk](https://www.football-data.co.uk/). The LangGraph `quant` node uses its output as a fixed numeric anchor, and the LLM agents reason on top of it instead of inventing probabilities.

| File | Role |
| --- | --- |
| `backend/app/services/quant_features.py` | Feature engineering for training and inference; pure pandas and numpy |
| `backend/app/services/quant_model.py` | `QuantModel`: load, predict, fall back, upload and download |
| `backend/scripts/download_football_data.py` | Downloads five leagues for 2023/24 and 2024/25 |
| `backend/scripts/train_quant.py` | Trains, calibrates, evaluates and saves; fills `team_form` |
| `backend/scripts/eval_quant.py` | Evaluates a saved model on one season |

### Features

The order below is part of the model contract.

| Feature | Source | Used in training | Used in inference |
| --- | --- | --- | --- |
| `home_form_5` | Average points over the last 5 matches | Earlier rows of the CSV | Form dict |
| `away_form_5` | Same, away team | Earlier rows of the CSV | Form dict |
| `home_form_5_goals_for` | Average goals scored over the last 5 | Earlier rows of the CSV | Form dict |
| `home_form_5_goals_against` | Average goals conceded over the last 5 | Earlier rows of the CSV | Form dict |
| `away_form_5_goals_for` | Same, away team | Earlier rows of the CSV | Form dict |
| `away_form_5_goals_against` | Same, away team | Earlier rows of the CSV | Form dict |
| `home_rest_days` | Days since the previous match, at most 14; 7 if there is none | CSV dates | Form dict |
| `away_rest_days` | Same, away team | CSV dates | Form dict |
| `implied_home` | `1 / odds`, scaled so that the three sum to 1 | `Avg*`, else `PS*`, else `B365*` | `odds_implied` |
| `implied_draw` | Same, draw | Same columns | `odds_implied` |
| `implied_away` | Same, away win | Same columns | `odds_implied` |
| `implied_overround` | Sum of the raw `1 / odds`, minus 1 | Same columns | `odds_implied` |
| `home_is_favorite` | 1 if `implied_home` is above `implied_away` | Derived | Derived |
| `league_code` | EPL 0, La Liga 1, Serie A 2, Bundesliga 3, Ligue 1 4 | File name | Input |

Each match sees only the matches before it, and form restarts every season. A team without earlier matches gets neutral form: 1.5 points, 1.4 scored and 1.3 conceded. A match without odds gets 1/3 for each outcome.

Pass `odds_implied` as raw `1 / odds` values. If they are already normalized, the bookmaker margin is unknown and recorded as 0. The training odds always had a margin of 3.5% to 6%, so the prediction shifts noticeably.

### Training pipeline

```text
football-data.co.uk CSVs          download_football_data.py
          |
          v
 feature engineering              quant_features.py
          |
          v
 XGBoost, multi:softprob          first 80% of 2023/24
          |
          v
 early stopping, calibration      last 20% of 2023/24
          |
          v
 metrics                          all of 2024/25, used for nothing else
          |
          v
 quant_v1.json + quant_v1.meta.json --> S3 (odie-models), with --upload
          |
          v
 team_form in Postgres            skipped with a warning if unreachable
```

If the validation season has no results, a random 20% of the training season replaces it.

### Results on 2024/25

| | Log-loss | Brier | Accuracy |
| --- | --- | --- | --- |
| Model, calibrated | 0.9810 | 0.5841 | 0.5377 |
| Model, raw | 0.9864 | 0.5871 | 0.5280 |
| Bookmaker odds alone | 0.9640 | 0.5731 | 0.5360 |

Lower is better for log-loss and Brier (0 to 2). **The model does not beat the odds it takes as input**, which is normal for closely priced leagues and one season of training data. Treat it as a sanity check: a gap between model and market is not evidence of value on its own. It also almost never picks a draw as the favorite.

### Calibration

Calibration uses Platt scaling (scikit-learn's `CalibratedClassifierCV` with `method="sigmoid"`), one curve per class, after which the three values are scaled to sum to 1. Isotonic regression was worse than no calibration here (log-loss 1.008), because 350 matches are too few for it. The fitted parameters are saved as plain numbers in the metadata.

### Model contract

- `quant_v1.json` is XGBoost's own JSON format, cut to the best round. Its output already is probabilities, so no softmax is applied.
- `quant_v1.meta.json` holds `version`, `trained_at_iso`, `data_hash`, `hyperparams`, `feature_names`, `feature_order`, `class_labels`, `calibration` and `metrics`. The top-level metrics describe the calibrated output; `raw` and `bookmaker` are listed next to them.
- Nothing is pickled. The model is rejected if its features or classes differ from what the code expects.
- The class order is always `["H", "D", "A"]`, as 0, 1 and 2.
- `predict()` returns a `QuantResult`: three probabilities rounded to 4 decimals, the favorite and its probability, `is_fallback`, `model_version` and the 14 features.

### Fallback

`QuantModel` loads the local files, or the S3 copy if there is no local model. `predict()` never raises. If loading or predicting fails, it returns the normalized odds with `is_fallback=True`, or 45% / 27% / 28% if there are no usable odds. A failed load is not repeated on every call, so call `load()` or restart the process to try again.

### Team form

Training writes one row per team to `team_form`, with its form after its latest match in the CSVs. Two limits matter to the `quant` node:

- Names are spelled as on football-data.co.uk (`Man United`), while The Odds API uses other spellings (`Manchester United`), so a mapping is needed. Until then, teams without a match use neutral form.
- `rest_days` is the gap between the team's two latest matches, not the rest before its next one.

### How to run

| Command | What it does |
| --- | --- |
| `make quant-bootstrap` | Downloads the data, trains, uploads the model and fills `team_form` |
| `make eval-quant` | Evaluates the saved model on 2024/25 |
| `make download-data` | Downloads the CSVs that are missing |
| `make train-quant` | Trains and uploads; `make upload-model` is the same for now |

## Request + SSE flow

## Security (OIDC + guardrails)

## Observability (Langfuse)

## Evaluation (DeepEval)
