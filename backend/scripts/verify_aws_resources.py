"""Check that the Terraform-managed AWS resources exist in LocalStack and work.

Usage: python -m scripts.verify_aws_resources [--endpoint URL] [--region REGION]

Exits 0 when no check fails, 1 otherwise. A model that is not uploaded
yet counts as skipped. Secret values are never printed.
"""

import argparse
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import get_settings

# Match the Terraform variable defaults in infra/terraform/variables.tf.
DEFAULT_PROJECT_NAME = "odie"
DEFAULT_ENVIRONMENT = "local"
DEFAULT_MODELS_BUCKET = "odie-models"
DEFAULT_ODDS_TABLE = "odie-odds-ticks"
EXPECTED_SCHEDULE = "rate(15 minutes)"
GSI_NAME = "market_time_idx"

SMOKE_KEY = "verify/smoke.txt"
SMOKE_MATCH_ID = "verify-smoke"
SMOKE_TICK_KEY = "1970-01-01T00:00:00Z#1x2_home#verify"


class CheckFailed(Exception):
    """Raised by a check whose call succeeded but whose result is wrong."""


class CheckSkipped(Exception):
    """Raised by a check that does not apply yet."""


@dataclass(frozen=True)
class Names:
    project: str
    environment: str
    models_bucket: str
    odds_table: str
    model_key: str

    @property
    def role(self) -> str:
        return f"{self.project}-lambda-ingest-role"

    @property
    def ssm_parameter(self) -> str:
        return f"/{self.project}/{self.environment}/odds_api_key"

    @property
    def event_rule(self) -> str:
        return f"{self.project}-fetch-odds"

    @property
    def log_group(self) -> str:
        return f"/aws/lambda/{self.project}-fetch-odds"

    @property
    def lambda_function(self) -> str:
        return f"{self.project}-fetch-odds"


def resolve_names() -> Names:
    """Read names from settings where it defines them, else use the Terraform defaults."""
    settings = get_settings()
    return Names(
        project=getattr(settings, "project_name", DEFAULT_PROJECT_NAME),
        environment=getattr(settings, "app_env", DEFAULT_ENVIRONMENT),
        models_bucket=getattr(settings, "models_bucket_name", DEFAULT_MODELS_BUCKET),
        odds_table=getattr(settings, "odds_table_name", DEFAULT_ODDS_TABLE),
        model_key=settings.quant_model_s3_key,
    )


def make_client_factory(endpoint: str, region: str) -> Callable[[str], Any]:
    """Return a function that builds a boto3 client for LocalStack."""
    settings = get_settings()
    # Fail fast when LocalStack is down instead of retrying for minutes.
    config = Config(connect_timeout=3, read_timeout=10, retries={"max_attempts": 1})

    def client(service: str) -> Any:
        return boto3.client(
            service,
            endpoint_url=endpoint,
            region_name=region,
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key.get_secret_value(),
            config=config,
        )

    return client


def expect(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailed(message)


def check_s3_bucket(client: Callable[[str], Any], names: Names) -> str:
    client("s3").head_bucket(Bucket=names.models_bucket)
    return names.models_bucket


def check_s3_round_trip(client: Callable[[str], Any], names: Names) -> str:
    s3 = client("s3")
    s3.put_object(Bucket=names.models_bucket, Key=SMOKE_KEY, Body=b"ok")
    try:
        body = s3.get_object(Bucket=names.models_bucket, Key=SMOKE_KEY)["Body"].read()
        expect(body == b"ok", f"read back {len(body)} bytes, expected b'ok'")
    finally:
        s3.delete_object(Bucket=names.models_bucket, Key=SMOKE_KEY)
    return "put, get, delete"


def check_dynamodb_table(client: Callable[[str], Any], names: Names) -> str:
    table = client("dynamodb").describe_table(TableName=names.odds_table)["Table"]
    keys = {item["KeyType"]: item["AttributeName"] for item in table["KeySchema"]}
    expect(keys == {"HASH": "match_id", "RANGE": "tick_key"}, f"unexpected key schema {keys}")
    gsis = {index["IndexName"] for index in table.get("GlobalSecondaryIndexes", [])}
    expect(GSI_NAME in gsis, f"GSI {GSI_NAME} missing (found {sorted(gsis)})")
    return f"{names.odds_table}, GSI {GSI_NAME}"


def check_dynamodb_round_trip(client: Callable[[str], Any], names: Names) -> str:
    dynamodb = client("dynamodb")
    key = {"match_id": {"S": SMOKE_MATCH_ID}, "tick_key": {"S": SMOKE_TICK_KEY}}
    dynamodb.put_item(
        TableName=names.odds_table,
        Item={
            **key,
            "market": {"S": "1x2_home"},
            "timestamp_iso": {"S": "1970-01-01T00:00:00Z"},
            "price": {"N": "2.0"},
        },
    )
    try:
        result = dynamodb.query(
            TableName=names.odds_table,
            KeyConditionExpression="match_id = :m",
            ExpressionAttributeValues={":m": {"S": SMOKE_MATCH_ID}},
        )
        expect(result["Count"] == 1, f"query returned {result['Count']} items, expected 1")
    finally:
        dynamodb.delete_item(TableName=names.odds_table, Key=key)
    return "put, query, delete"


def check_iam_role(client: Callable[[str], Any], names: Names) -> str:
    iam = client("iam")
    iam.get_role(RoleName=names.role)
    policies = iam.list_role_policies(RoleName=names.role)["PolicyNames"]
    expect(len(policies) >= 1, "no inline policy attached")
    return f"{names.role}, {len(policies)} inline policy"


def check_ssm_parameter(client: Callable[[str], Any], names: Names) -> str:
    # Only the metadata is used; the value is never printed.
    parameter = client("ssm").get_parameter(Name=names.ssm_parameter, WithDecryption=False)
    kind = parameter["Parameter"]["Type"]
    expect(kind == "SecureString", f"type is {kind}, expected SecureString")
    return f"{names.ssm_parameter} (SecureString)"


def check_event_rule(client: Callable[[str], Any], names: Names) -> str:
    rule = client("events").describe_rule(Name=names.event_rule)
    schedule = rule.get("ScheduleExpression")
    expect(schedule == EXPECTED_SCHEDULE, f"schedule is {schedule!r}")
    return f"{names.event_rule}, {schedule}"


def check_log_group(client: Callable[[str], Any], names: Names) -> str:
    groups = client("logs").describe_log_groups(logGroupNamePrefix=names.log_group)["logGroups"]
    matches = [group for group in groups if group["logGroupName"] == names.log_group]
    expect(len(matches) == 1, f"found {len(matches)} log groups named {names.log_group}")
    return f"{names.log_group}, {matches[0].get('retentionInDays')} days"


def check_lambda_function(client: Callable[[str], Any], names: Names) -> str:
    function = client("lambda").get_function(FunctionName=names.lambda_function)
    config = function["Configuration"]
    expect(config["Runtime"] == "python3.11", f"runtime is {config['Runtime']}")
    expect(config["Handler"] == "handler.lambda_handler", f"handler is {config['Handler']}")
    # Only the name is checked; environment values are never printed.
    variables = config.get("Environment", {}).get("Variables", {})
    expect("ODDS_TABLE_NAME" in variables, "ODDS_TABLE_NAME is not set")
    return f"{names.lambda_function}, {config['Runtime']}"


def check_event_target(client: Callable[[str], Any], names: Names) -> str:
    targets = client("events").list_targets_by_rule(Rule=names.event_rule)["Targets"]
    expect(len(targets) == 1, f"rule has {len(targets)} targets, expected 1")
    suffix = f":function:{names.lambda_function}"
    expect(targets[0]["Arn"].endswith(suffix), f"target is {targets[0]['Arn']}")
    return f"{names.event_rule} -> {names.lambda_function}"


def check_quant_model(client: Callable[[str], Any], names: Names) -> str:
    try:
        model = client("s3").head_object(Bucket=names.models_bucket, Key=names.model_key)
    except ClientError as error:
        if error.response["Error"]["Code"] in ("404", "NoSuchKey"):
            raise CheckSkipped("model not uploaded yet") from error
        raise
    return f"{names.model_key}, {model['ContentLength'] / 1024:.0f} KB"


CHECKS: list[tuple[str, Callable[[Callable[[str], Any], Names], str]]] = [
    ("S3 bucket exists", check_s3_bucket),
    ("S3 round-trip", check_s3_round_trip),
    ("DynamoDB table exists", check_dynamodb_table),
    ("DynamoDB round-trip", check_dynamodb_round_trip),
    ("IAM role exists", check_iam_role),
    ("SSM parameter exists", check_ssm_parameter),
    ("EventBridge rule exists", check_event_rule),
    ("CloudWatch log group exists", check_log_group),
    ("Lambda function exists", check_lambda_function),
    ("EventBridge target is Lambda", check_event_target),
    ("Quant model uploaded", check_quant_model),
]


def describe_error(error: Exception) -> str:
    """Summarise an error without echoing request contents."""
    if isinstance(error, ClientError):
        details = error.response.get("Error", {})
        return f"{details.get('Code', 'ClientError')}: {details.get('Message', '')}".strip()
    if isinstance(error, CheckFailed):
        return str(error)
    return type(error).__name__


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Verify Odie's AWS resources in LocalStack.")
    parser.add_argument("--endpoint", default=settings.aws_endpoint_url, help="AWS endpoint URL")
    parser.add_argument("--region", default=settings.aws_default_region, help="AWS region")
    args = parser.parse_args()

    names = resolve_names()
    client = make_client_factory(args.endpoint, args.region)
    print(f"Verifying AWS resources at {args.endpoint} ({args.region})\n")

    results: list[tuple[str, str, str]] = []
    for label, check in CHECKS:
        try:
            results.append((label, "PASS", check(client, names)))
        except CheckSkipped as reason:
            results.append((label, "SKIP", f"({reason})"))
        except (ClientError, BotoCoreError, CheckFailed) as error:
            results.append((label, "FAIL", describe_error(error)))

    width = max(len(label) for label, _, _ in results)
    for label, status, detail in results:
        print(f"{status}  {label:<{width}}  {detail}")

    statuses = [status for _, status, _ in results]
    skipped = f", {statuses.count('SKIP')} skipped" if "SKIP" in statuses else ""
    print(f"\n{statuses.count('PASS')}/{len(statuses)} checks passed{skipped}.")
    return 1 if "FAIL" in statuses else 0


if __name__ == "__main__":
    sys.exit(main())
