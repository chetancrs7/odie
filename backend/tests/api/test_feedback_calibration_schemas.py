"""Tests for the bodies of the feedback, calibration and settlement endpoints."""

from datetime import UTC, datetime
from typing import Any, get_args
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.v1.schemas import (
    AnalyzeRequest,
    CalibrationResponse,
    FeedbackGetResponse,
    FeedbackIn,
    FeedbackOut,
    InternalSettleRequest,
    ReliabilityResponse,
    SettlementItem,
)
from app.db.models import Feedback
from app.services.calibration_service import (
    SELECTION_WIN_MAP,
    compute_calibration_buckets,
    summarize_reliability,
)
from app.services.feedback_service import feedback_to_dict


def analyze_request(**fields: Any) -> AnalyzeRequest:
    return AnalyzeRequest.model_validate(
        {"match_id": str(uuid4()), "selection": "1x2_home", **fields}
    )


@pytest.mark.parametrize(
    "fields",
    [{"useful": True}, {"verdict_right": False}, {"note": "hi"}, {"note": "x" * 500}],
    ids=["useful", "verdict_right", "note", "long note"],
)
def test_feedback_needs_only_one_answer(fields: dict[str, Any]) -> None:
    assert FeedbackIn.model_validate(fields).model_dump(exclude_unset=True) == fields


@pytest.mark.parametrize(
    "fields",
    [{}, {"useful": None}, {"note": " "}, {"note": "x" * 501}, {"useful": True, "note": "a\x00"}],
    ids=["empty", "null", "blank note", "long note", "NUL"],
)
def test_invalid_feedback(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        FeedbackIn.model_validate(fields)


def test_feedback_response() -> None:
    row = Feedback(
        id=1,
        analysis_id=uuid4(),
        user_id="user",
        useful=True,
        created_at=datetime(2026, 1, 2, tzinfo=UTC),
    )
    feedback = FeedbackOut.model_validate(feedback_to_dict(row))
    assert (feedback.useful, feedback.verdict_right, feedback.note) == (True, None, None)
    assert feedback.created_at_iso == "2026-01-02T00:00:00+00:00"
    assert FeedbackGetResponse(feedback=None).model_dump() == {"feedback": None}


def test_calibration_and_reliability_responses() -> None:
    rows = [{"estimate": 0.7, "selection": "1x2_home", "actual_outcome": "home"}]
    counts = ["total", "useful_true", "useful_false", "verdict_right_true", "verdict_right_false"]
    calibration = {
        "user_id": "user",
        "estimates": compute_calibration_buckets(rows),
        "feedback": dict.fromkeys(counts, 0),
    }
    assert CalibrationResponse.model_validate(calibration).model_dump() == calibration

    groups = summarize_reliability([{"key": "EPL", "verdict_right": True}])
    reliability = {"group_by": "league", "groups": groups}
    assert ReliabilityResponse.model_validate(reliability).model_dump() == reliability


def test_settlements_accept_the_outcomes_of_all_markets() -> None:
    outcomes = {outcome for results in SELECTION_WIN_MAP.values() for outcome in results}
    assert set(get_args(SettlementItem.model_fields["actual_outcome"].annotation)) == outcomes
    for outcome in outcomes:
        SettlementItem.model_validate({"analysis_id": uuid4(), "actual_outcome": outcome})
    with pytest.raises(ValidationError):
        SettlementItem.model_validate({"analysis_id": uuid4(), "actual_outcome": "win"})


def test_at_most_200_settlements() -> None:
    item = {"analysis_id": str(uuid4()), "actual_outcome": "home"}
    request = InternalSettleRequest.model_validate({"settlements": [item] * 200})
    assert len(request.settlements) == 200
    with pytest.raises(ValidationError):
        InternalSettleRequest.model_validate({"settlements": [item] * 201})


def test_estimate_in_a_deep_analysis() -> None:
    assert analyze_request(user_estimate=0.65).user_estimate == 0.65
    assert analyze_request().user_estimate is None


@pytest.mark.parametrize("estimate", [0.0, 1.0, -0.1, 65, float("nan")])
def test_estimate_must_be_between_0_and_1(estimate: float) -> None:
    with pytest.raises(ValidationError):
        analyze_request(user_estimate=estimate)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("user_estimate", 0.65),
        ("user_claim", "The striker is out"),
        ("bet_context", {"user_odds": 1.9}),
    ],
)
def test_quick_mode_rejects_personal_inputs(name: str, value: Any) -> None:
    with pytest.raises(ValidationError, match=f"{name} requires depth_mode='deep'"):
        analyze_request(depth_mode="quick", **{name: value})
