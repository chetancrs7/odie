"""Tests for the ingestion Lambda's handler, writing to DynamoDB in LocalStack."""

import re
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

pytestmark = pytest.mark.aws

MARKETS = {
    "1x2_home",
    "1x2_draw",
    "1x2_away",
    "ou25_over",
    "ou25_under",
    "btts_yes",
    "btts_no",
}
INGESTED_AT = "2025-03-15T10:00:00Z"


def stored_ticks(table: Any) -> list[dict[str, Any]]:
    """Return the ticks written by these tests."""
    items: list[dict[str, Any]] = []
    request: dict[str, Any] = {
        "FilterExpression": "ingested_at = :t",
        "ExpressionAttributeValues": {":t": INGESTED_AT},
    }
    while True:
        page = table.scan(**request)
        items.extend(page["Items"])
        if "LastEvaluatedKey" not in page:
            return items
        request["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def test_handler_writes_ticks_once(
    odds_table: Any, run_handler: Callable[[], dict[str, Any]]
) -> None:
    first = run_handler()

    assert first["errors"] == []
    assert first["mode"] == "synthetic"
    assert first["written"] == first["opening"] == first["ticks_generated"] > 0

    ticks = stored_ticks(odds_table)
    assert len(ticks) == first["written"]
    for tick in ticks:
        assert tick["market"] in MARKETS
        assert re.fullmatch(r"\d+\.\d{3}", tick["price"])
        # boto3 returns every DynamoDB number as a Decimal.
        assert isinstance(tick["expires_at"], Decimal)
        assert tick["expires_at"] == int(tick["expires_at"])
    assert any(tick["is_opening"] is True for tick in ticks)

    second = run_handler()

    assert second["written"] == 0
    assert second["skipped"] == first["written"]
    assert len(stored_ticks(odds_table)) == first["written"]


def test_handler_stores_only_changed_prices(
    odds_table: Any, run_handler: Callable[[], dict[str, Any]]
) -> None:
    run_handler()
    tick = stored_ticks(odds_table)[0]
    odds_table.update_item(
        Key={"match_id": tick["match_id"], "tick_key": tick["tick_key"]},
        UpdateExpression="SET price = :p",
        ExpressionAttributeValues={":p": "9.990"},
    )

    summary = run_handler()

    assert (summary["written"], summary["opening"]) == (1, 0)
