"""Copy odds ticks and their matches from DynamoDB to Postgres.

Usage: python -m scripts.sync_ticks_to_postgres [--dry-run] [--limit N]

Safe to repeat: ticks that are already in Postgres are skipped.
"""

import argparse
import sys
from datetime import UTC, datetime
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionFactory
from app.services.odds_ingest import insert_ticks, upsert_matches


def scan_ticks(limit: int | None = None) -> list[dict[str, Any]]:
    """Read every tick from DynamoDB, or the first `limit` that the scan returns."""
    settings = get_settings()
    table = boto3.resource(
        "dynamodb",
        endpoint_url=settings.aws_endpoint_url,
        region_name=settings.aws_default_region,
        aws_access_key_id=settings.aws_access_key_id,
        aws_secret_access_key=settings.aws_secret_access_key.get_secret_value(),
        config=Config(connect_timeout=3, retries={"max_attempts": 2}),
    ).Table(settings.odds_table_name)

    items: list[dict[str, Any]] = []
    request: dict[str, Any] = {}
    while limit is None or len(items) < limit:
        if limit is not None:
            request["Limit"] = limit - len(items)
        page = table.scan(**request)
        items.extend(page["Items"])
        if "LastEvaluatedKey" not in page:
            break
        request["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return items


def sync(session: Session, limit: int | None = None, dry_run: bool = False) -> dict[str, int]:
    """Copy ticks to Postgres and commit. A dry run rolls back, so its counts are exact."""
    # Oldest first, so each match ends up with its most recently ingested details.
    items = sorted(scan_ticks(limit), key=lambda item: item["ingested_at"])
    matches_upserted = upsert_matches(session, items, datetime.now(UTC))
    inserted = insert_ticks(session, items)
    if dry_run:
        session.rollback()
    else:
        session.commit()
    return {
        "matches_upserted": matches_upserted,
        "ticks_inserted": inserted,
        "ticks_skipped": len(items) - inserted,
        "scanned": len(items),
    }


def positive_int(value: str) -> int:
    """Argparse type for a whole number of at least 1."""
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def main() -> int:
    parser = argparse.ArgumentParser(description="Copy odds ticks from DynamoDB to Postgres.")
    parser.add_argument("--dry-run", action="store_true", help="show the counts, change nothing")
    parser.add_argument("--limit", type=positive_int, help="maximum number of ticks to scan")
    args = parser.parse_args()

    try:
        with SessionFactory() as session:
            summary = sync(session, limit=args.limit, dry_run=args.dry_run)
    except (BotoCoreError, ClientError) as error:
        print(f"Could not read DynamoDB ({type(error).__name__}).", file=sys.stderr)
        print("Is LocalStack running, and has `make tf-apply` been run?", file=sys.stderr)
        return 1
    except SQLAlchemyError as error:
        print(f"Could not write to Postgres ({type(error).__name__}).", file=sys.stderr)
        print("Is Postgres running, and has `make db-migrate` been run?", file=sys.stderr)
        return 1

    print("Dry run, nothing was saved:" if args.dry_run else "Sync complete:")
    for name, value in summary.items():
        print(f"  {name:<16} {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
