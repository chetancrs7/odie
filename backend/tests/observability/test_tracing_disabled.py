from uuid import uuid4

import pytest

from app.agents.observability import (
    analysis_trace,
    create_callback_handler,
    mcp_span,
    score_analysis,
)
from app.agents.observability.tracing import NoopCallbackHandler, build_analysis_metadata


def test_everything_does_nothing() -> None:
    analysis_id = str(uuid4())
    with analysis_trace(analysis_id, metadata={"a": 1}) as trace:
        assert trace.id == analysis_id.replace("-", "")
        trace.update(output="x")
        with mcp_span("get_match_info", {"match_id": "m"}) as span:
            span.update(output="x")
    score_analysis(analysis_id, "useful", 1)
    assert isinstance(create_callback_handler(), NoopCallbackHandler)


def test_errors_of_the_body_are_raised() -> None:
    with pytest.raises(ValueError, match="body"), analysis_trace(str(uuid4())):
        with mcp_span("get_match_info"):
            raise ValueError("body")


def test_metadata_has_no_personal_data() -> None:
    metadata = build_analysis_metadata(
        {
            "match_id": "m1",
            "selection": "1x2_home",
            "depth_mode": "deep",
            "user_id": "guest:secret-user",
            "user_claim": "secret claim",
            "bet_context": {"stake": 123.45},
            "match_info": {"league": "EPL"},
            "user_profile": {"risk_appetite": "aggressive"},
        }
    )
    assert metadata == {
        "match_id": "m1",
        "selection": "1x2_home",
        "depth_mode": "deep",
        "league": "EPL",
        "has_bet_context": True,
        "has_claim": True,
        "appetite": "aggressive",
        "user_id_present": True,
        "is_guest": True,
    }


def test_metadata_of_an_empty_state() -> None:
    metadata = build_analysis_metadata({})
    assert metadata["appetite"] == "balanced"
    assert not (metadata["user_id_present"] or metadata["is_guest"] or metadata["has_claim"])
