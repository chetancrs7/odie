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
| IAM role and inline policy | `aws_iam_role.lambda_ingest`, `aws_iam_role_policy.lambda_ingest` | Execution role with write access to the table, read access to the bucket's objects, the one SSM parameter and the one log group | Attached to the Lambda in `feat/ingestion` |
| SSM parameter | `aws_ssm_parameter.odds_api_key` (`/odie/<env>/odds_api_key`) | SecureString holding the odds API key; Terraform never overwrites a manually set value | The Lambda reads the key at runtime |
| CloudWatch log group | `aws_cloudwatch_log_group.lambda_fetch_odds` (`/aws/lambda/odie-fetch-odds`) | Lambda logs with 14-day retention | Receives the Lambda's logs |
| EventBridge rule | `aws_cloudwatch_event_rule.fetch_odds` (`odie-fetch-odds`) | `rate(15 minutes)` schedule, with no target yet | The Lambda is attached as its target in `feat/ingestion` |

That is seven resources, plus three S3 bucket settings (versioning, encryption, public access block) that Terraform manages as separate resources.

### What's simulated and what isn't

LocalStack covers S3, DynamoDB, IAM, SSM, EventBridge, Lambda and CloudWatch Logs. All but Lambda are in use now; the Lambda is deployed in `feat/ingestion`. LocalStack does not enforce IAM policies by default, so the policy documents least privilege rather than proving it. There is no Bedrock, because Odie uses Groq's free tier for LLM calls, and no VPC, which the free-tier design doesn't need. The free LocalStack image keeps nothing across restarts, so run `make tf-apply` again after one.

### How to run

| Command | What it does |
| --- | --- |
| `make dev-up` | Starts Postgres, LocalStack and Keycloak |
| `make tf-init` | Downloads the AWS provider |
| `make tf-fmt` / `make tf-validate` | Formats and validates the configuration |
| `make tf-plan` | Saves a plan to `infra/terraform/tfplan` |
| `make tf-apply` | Applies the saved plan, or plans and applies afresh |
| `make tf-verify` | Runs `backend/scripts/verify_aws_resources.py`: 8 checks, including S3 and DynamoDB round trips |
| `make tf-destroy` | Removes every resource |

The `terraform` CI job runs fmt, init, validate, apply, verify and destroy against a LocalStack service container.

## Request + SSE flow

## Security (OIDC + guardrails)

## Observability (Langfuse)

## Evaluation (DeepEval)
