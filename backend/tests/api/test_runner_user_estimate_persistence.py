"""Tests for saving the user's own estimate."""

from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from app.core.auth import Principal
from app.db.models import UserEstimate
from app.db.session import SessionLocal
from app.services.analysis_runner import run_analysis
from tests.api.test_runner_persistence import (
    GUEST,
    final_state,
    load,
    mcp,  # noqa: F401  (replaces the MCP server in every test)
    request,
    use_graph,
)

pytestmark = pytest.mark.db

USER = Principal(subject="test-user-estimate-1", is_guest=False, roles=["user"], token_type="oidc")


def load_estimates(analysis_id: str) -> list[UserEstimate]:
    with SessionLocal() as session:
        return list(session.scalars(select(UserEstimate).filter_by(analysis_id=UUID(analysis_id))))


@pytest.mark.parametrize("principal", [USER, GUEST], ids=["signed-in", "guest"])
async def test_estimate_is_saved_and_kept_from_the_graph(
    monkeypatch: pytest.MonkeyPatch, seeded_match: dict[str, Any], principal: Principal
) -> None:
    graph = use_graph(monkeypatch, final_state())

    # The seeded match deletes its analyses, and with them the estimates, after the test.
    result = await run_analysis(principal, request(seeded_match, user_estimate=0.65))

    [row] = load_estimates(result.analysis_id)
    assert (row.user_id, row.estimate) == (principal.subject, Decimal("0.650"))
    assert row.actual_outcome is None
    assert load(result.analysis_id).report_json["meta"]["user_estimate"] == 0.65
    assert "user_estimate" not in graph.inputs[0]


async def test_without_an_estimate_there_is_no_row(
    monkeypatch: pytest.MonkeyPatch, seeded_match: dict[str, Any]
) -> None:
    use_graph(monkeypatch, final_state())
    result = await run_analysis(USER, request(seeded_match))

    assert load_estimates(result.analysis_id) == []
    assert load(result.analysis_id).report_json["meta"]["user_estimate"] is None
