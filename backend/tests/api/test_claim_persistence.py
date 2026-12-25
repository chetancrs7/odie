"""Tests for saving a claim and its analysis."""

from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from app.agents.schemas import ClaimAnalysis
from app.db.models import UserClaim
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

CLAIM = "I heard the striker is out"
EVIDENCE = [
    {"kind": "news", "id": 1, "title": "Stürmer fällt aus", "url": None, "similarity": 0.7},
    {"kind": "precedent", "id": 2, "summary": "Steam move", "similarity": 0.41},
]


@pytest.mark.parametrize(
    ("status", "priced_in"),
    [
        ("already_priced_in", True),
        ("partially_priced_in", True),
        ("not_priced_in", False),
        ("no_evidence", None),
        ("error", None),
        ("skipped", None),
        ("not_implemented", None),
    ],
)
async def test_claim_is_saved(
    monkeypatch: pytest.MonkeyPatch,
    seeded_match: dict[str, Any],
    status: str,
    priced_in: bool | None,
) -> None:
    analysis = ClaimAnalysis.model_validate(
        {"status": status, "claim_text": CLAIM, "confidence": 0.8, "evidence": EVIDENCE}
    ).model_dump()
    use_graph(monkeypatch, final_state(claim_analysis=analysis))

    # The seeded match deletes its analyses, and with them the claims, after the test.
    result = await run_analysis(GUEST, request(seeded_match, user_claim=CLAIM))

    with SessionLocal() as session:
        query = select(UserClaim).filter_by(analysis_id=UUID(result.analysis_id))
        saved = session.scalars(query).one()
    assert (saved.claim_text, saved.verdict_text) == (CLAIM, status)
    assert saved.priced_in is priced_in
    assert saved.evidence == EVIDENCE
    assert load(result.analysis_id).report_json["meta"]["claim_analysis"] == analysis
