# Odie architecture

> Placeholder: each section below will be filled in by the branch that builds it.

## System overview

## LangGraph state machine

## MCP tool server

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

The quant model gives baseline home, draw and away probabilities for a match, from team form and bookmaker odds. It is an XGBoost classifier trained offline on free data from [football-data.co.uk](https://www.football-data.co.uk/). The LangGraph `quant` node will use its output as a fixed numeric anchor, and the LLM agents will reason on top of it instead of inventing probabilities. That node is not built yet; this section covers the service it will call.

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

Training writes one row per team to `team_form`, with its form after its latest match in the CSVs. Two limits matter to the future `quant` node:

- Names are spelled as on football-data.co.uk (`Man United`), while The Odds API uses other spellings (`Manchester United`), so a mapping is needed.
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
