"""Shared fixtures for database, LocalStack and API tests."""

import os

# Before the first import of the app, which reads the settings only once. Fixed values keep a
# developer's own .env from changing the results.
os.environ.setdefault("GUEST_TOKEN_SECRET", "test-guest-secret")
os.environ.setdefault("INTERNAL_API_TOKEN", "test-internal-token")
os.environ.setdefault("DEV_AUTH_BYPASS_USER", "")
os.environ.setdefault("MCP_SERVER_ENABLED", "true")
# Not setdefault: tests must never send traces to a real project.
os.environ["LANGFUSE_ENABLED"] = "false"
os.environ["LANGFUSE_PUBLIC_KEY"] = ""
os.environ["LANGFUSE_SECRET_KEY"] = ""

# ruff: noqa: E402
from collections.abc import Callable, Iterator
from typing import Any

import boto3
import pytest
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import engine
from app.services import ingest_core
from scripts.run_ingest_local import load_handler

# Far enough in the past that test ticks never mix with ones ingested today.
INGEST_NOW = "2025-03-15T10:00:00Z"


@pytest.fixture(autouse=True)
def no_reranking(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the graph from downloading the cross-encoder."""
    monkeypatch.setattr(get_settings(), "rag_rerank_enabled", False)


@pytest.fixture(scope="session")
def db_available() -> None:
    """Skip database tests when Postgres is unreachable.

    With RUN_DB_TESTS=1, as in CI, an unreachable database is an error instead.
    """
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        if os.getenv("RUN_DB_TESTS") == "1":
            raise
        pytest.skip("Postgres is not reachable")


@pytest.fixture
def db_session(db_available: None) -> Iterator[Session]:
    """Yield a session whose changes, even committed ones, are undone after the test."""
    with engine.connect() as connection:
        transaction = connection.begin()
        # commit() inside the test only releases a savepoint of the outer transaction.
        with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


@pytest.fixture(scope="session")
def aws_available() -> None:
    """Skip AWS tests when LocalStack or its odds table is missing.

    With RUN_AWS_TESTS=1, as in CI, that is an error instead.
    """
    try:
        settings = get_settings()
        client = boto3.client(
            "dynamodb",
            endpoint_url=settings.aws_endpoint_url,
            region_name=settings.aws_default_region,
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key.get_secret_value(),
            config=Config(connect_timeout=2, read_timeout=10, retries={"max_attempts": 1}),
        )
        tables = client.list_tables()["TableNames"]
    except (BotoCoreError, ClientError):
        if os.getenv("RUN_AWS_TESTS") == "1":
            raise
        pytest.skip("LocalStack is not reachable")
    if settings.odds_table_name not in tables:
        message = f"DynamoDB table {settings.odds_table_name} does not exist; run make tf-apply"
        if os.getenv("RUN_AWS_TESTS") == "1":
            pytest.fail(message)
        pytest.skip(message)


@pytest.fixture
def odds_table(aws_available: None, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """Yield the DynamoDB table without test ticks, and remove the test's own afterwards."""
    settings = get_settings()
    monkeypatch.setenv("AWS_ENDPOINT_URL", settings.aws_endpoint_url)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", settings.aws_access_key_id)
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", settings.aws_secret_access_key.get_secret_value())
    monkeypatch.setenv("AWS_DEFAULT_REGION", settings.aws_default_region)
    monkeypatch.setenv("ODDS_TABLE_NAME", settings.odds_table_name)
    table = boto3.resource("dynamodb").Table(settings.odds_table_name)

    events = ingest_core.generate_synthetic_events(INGEST_NOW, ["soccer_epl"], 3)
    match_ids = [ingest_core.match_id_for(event["id"]) for event in events]

    def remove_test_ticks() -> None:
        for match_id in match_ids:
            for item in query_ticks(table, match_id):
                table.delete_item(Key={"match_id": match_id, "tick_key": item["tick_key"]})

    remove_test_ticks()
    yield table
    remove_test_ticks()


@pytest.fixture
def run_handler(odds_table: Any) -> Callable[[], dict[str, Any]]:
    """Return a function that runs the Lambda handler on fixed synthetic input."""
    handler = load_handler()
    return lambda: handler({"force_synthetic": True, "now_iso": INGEST_NOW}, None)


def query_ticks(table: Any, match_id: str) -> list[dict[str, Any]]:
    """Return a match's ticks, oldest first."""
    items: list[dict[str, Any]] = table.query(
        KeyConditionExpression="match_id = :m", ExpressionAttributeValues={":m": match_id}
    )["Items"]
    return items
