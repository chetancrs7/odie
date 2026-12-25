"""Run the whole graph on the same data for users with different risk appetites."""

import pytest

from app.agents import llm
from app.agents.graph import run_graph
from app.agents.nodes import load_user_context, quant
from app.agents.schemas import MovementVerdict
from app.agents.state import new_state
from tests.agents.fake_llm import CANNED, FakeStructuredLLM
from tests.agents.mock_mcp import MockMCPClient
from tests.agents.samples import MATCH_ID
from tests.agents.test_full_graph_mocked_llm import BASELINE

# The fixture's best current price is 1.90, so this gives an expected value of +2.5%.
PROBABILITY = 1.025 / 1.9


@pytest.mark.parametrize(
    ("appetite", "expected"),
    [("conservative", "WAIT"), ("balanced", "VALUE"), ("aggressive", "VALUE")],
)
async def test_verdict_follows_the_appetite(
    monkeypatch: pytest.MonkeyPatch, mcp_client: MockMCPClient, appetite: str, expected: str
) -> None:
    verdict = CANNED[MovementVerdict].model_copy(update={"confidence": 0.65})
    model = FakeStructuredLLM({MovementVerdict: verdict})
    monkeypatch.setattr(llm, "get_deep_llm", lambda: model)
    baseline = {**BASELINE, "home_prob": PROBABILITY}
    monkeypatch.setattr(quant, "_predict", lambda *_: baseline)
    # The first node sets user_profile, so a value in the initial state would be lost.
    profile = {"risk_appetite": appetite, "user_exists": True}
    monkeypatch.setattr(load_user_context, "_fetch_profile", lambda user_id: profile)

    state = await run_graph(new_state(MATCH_ID, "1x2_home", user_id="user-1"))

    assert state["errors"] == []
    assessment, report = state["risk_assessment"], state["final_report"]
    assert assessment is not None and report is not None
    assert assessment["ev_pct"] == 2.5
    assert (assessment["appetite"], assessment["recommendation"]) == (appetite, expected)
    assert report["verdict"] == expected
