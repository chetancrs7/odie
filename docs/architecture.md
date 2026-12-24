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
| `make tf-verify` | Runs `backend/scripts/verify_aws_resources.py`: 10 checks, including S3 and DynamoDB round trips |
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

## Request + SSE flow

## Security (OIDC + guardrails)

## Observability (Langfuse)

## Evaluation (DeepEval)
