"""Tests for running the graph and saving the result, with fake graphs."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select

from app.agents import llm
from app.api.v1.schemas import AnalyzeRequest
from app.core.auth import Principal
from app.core.config import get_settings
from app.db.models import Analysis, BetContext, UserClaim
from app.db.session import SessionLocal
from app.mcp_server.client import set_mcp_client_for_testing
from app.services import analysis_runner
from app.services.analysis_runner import AnalysisRunError, run_analysis
from tests.agents.mock_mcp import make_default_mock
from tests.api.conftest import REPORT

pytestmark = pytest.mark.db

GUEST = Principal(subject="guest:test", is_guest=True, roles=["guest"], token_type="guest")


class FakeGraph:
    """Returns `state` as the final state, or raises it."""

    def __init__(self, state: dict[str, Any] | Exception, events: list[Any] | None = None) -> None:
        self.state = state
        self.events = events or []
        self.inputs: list[dict[str, Any]] = []

    async def ainvoke(self, state: dict[str, Any], config: Any = None) -> dict[str, Any]:
        self.inputs.append(state)
        if isinstance(self.state, Exception):
            raise self.state
        return self.state

    async def astream_events(
        self, state: dict[str, Any], version: str, config: Any = None
    ) -> AsyncIterator[Any]:
        assert version == "v2"
        for event in self.events:
            yield event
        output = await self.ainvoke(state)
        yield {
            "event": "on_chain_end",
            "name": "LangGraph",
            "parent_ids": [],
            "data": {"output": output},
        }


class FakeMCP:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.error: Exception | None = None

    async def init(self) -> None:
        self.calls.append("init")
        if self.error:
            raise self.error

    async def close(self) -> None:
        self.calls.append("close")


@pytest.fixture(autouse=True)
def mcp(monkeypatch: pytest.MonkeyPatch) -> FakeMCP:
    fake = FakeMCP()
    monkeypatch.setattr(analysis_runner, "init_mcp_client", fake.init)
    monkeypatch.setattr(analysis_runner, "close_mcp_client", fake.close)
    monkeypatch.setattr(analysis_runner, "TOKEN_EVENT_PAUSE_SECONDS", 0)
    return fake


def use_graph(
    monkeypatch: pytest.MonkeyPatch, state: Any, events: list[Any] | None = None
) -> FakeGraph:
    graph = FakeGraph(state, events)
    monkeypatch.setattr(analysis_runner, "get_graph", lambda: graph)
    return graph


def final_state(**changes: Any) -> dict[str, Any]:
    return {
        "final_report": {**REPORT, "narrative": "This is a guaranteed win at 1.90."},
        "movement_analysis": {"type": "sharp", "reasoning": "A sure bet."},
        "trace": [{"node": "synthesizer", "summary": "done", "status": "ok"}],
        "errors": ["quant: no model"],
        **changes,
    }


def request(match: dict[str, Any], **fields: Any) -> AnalyzeRequest:
    return AnalyzeRequest.model_validate(
        {"match_id": match["match_id"], "selection": "1x2_home", **fields}
    )


def load(analysis_id: str) -> Analysis:
    with SessionLocal() as session:
        return session.get_one(Analysis, UUID(analysis_id))


def count_analyses(match: dict[str, Any]) -> int:
    with SessionLocal() as session:
        query = select(Analysis.id).where(Analysis.match_id == UUID(match["match_id"]))
        return len(session.scalars(query).all())


async def test_result_is_filtered_and_saved(
    monkeypatch: pytest.MonkeyPatch, seeded_match: dict[str, Any], mcp: FakeMCP
) -> None:
    use_graph(monkeypatch, final_state())

    result = await run_analysis(GUEST, request(seeded_match))

    row = load(result.analysis_id)
    assert (row.verdict, row.user_id, row.market) == ("VALUE", "guest:test", "1x2_home")
    assert (float(row.confidence or 0), float(row.ev_pct or 0)) == (0.72, 3.4)
    assert row.share_token == result.share_token and len(result.share_token) == 32
    assert isinstance(row.latency_ms, int)
    narrative = "This is a (no outcome is certain) at 1.90."
    assert row.report_json["narrative"] == result.report["narrative"] == narrative
    meta = row.report_json["meta"]
    assert meta["guardrail_flags"] == [
        "narrative:guaranteed",
        "movement_analysis.reasoning:sure_thing",
    ]
    assert meta["movement"]["reasoning"] == "A (no outcome is certain)."
    assert meta["errors"] == result.errors == ["quant: no model"]
    assert meta["is_placeholder"] is False
    assert mcp.calls == ["init", "close"]


@pytest.mark.parametrize(
    ("claim_analysis", "priced_in", "verdict_text", "evidence"),
    [
        ({"status": "not_implemented", "evidence": []}, None, "not_implemented", None),
        (
            {"status": "already_priced_in", "evidence": [{"a": 1}]},
            True,
            "already_priced_in",
            [{"a": 1}],
        ),
        ({"status": "not_priced_in"}, False, "not_priced_in", None),
        (None, None, None, None),
    ],
    ids=["stub", "priced in", "not priced in", "missing"],
)
async def test_bet_and_claim_are_saved(
    monkeypatch: pytest.MonkeyPatch,
    seeded_match: dict[str, Any],
    claim_analysis: dict[str, Any] | None,
    priced_in: bool | None,
    verdict_text: str | None,
    evidence: Any,
) -> None:
    graph = use_graph(monkeypatch, final_state(claim_analysis=claim_analysis))
    bet = {"user_odds": 2.1, "stake": 10.5, "bet_type": "multi", "legs": [{"team": "A"}]}

    result = await run_analysis(
        GUEST, request(seeded_match, user_claim="Keeper out", bet_context=bet)
    )

    assert graph.inputs[0]["user_claim"] == "Keeper out"
    assert graph.inputs[0]["bet_context"] == {"selection": "1x2_home", **bet}
    assert graph.inputs[0]["user_id"] == "guest:test"
    with SessionLocal() as session:
        analysis_id = UUID(result.analysis_id)
        saved_bet = session.scalars(select(BetContext).filter_by(analysis_id=analysis_id)).one()
        claim = session.scalars(select(UserClaim).filter_by(analysis_id=analysis_id)).one()
    assert (float(saved_bet.user_odds), float(saved_bet.stake or 0)) == (2.1, 10.5)
    assert (saved_bet.bet_type, saved_bet.legs) == ("multi", [{"team": "A"}])
    assert (claim.claim_text, claim.priced_in) == ("Keeper out", priced_in)
    assert (claim.verdict_text, claim.evidence) == (verdict_text, evidence)


async def test_streaming_emits_events_and_saves(
    monkeypatch: pytest.MonkeyPatch, seeded_match: dict[str, Any]
) -> None:
    node = {"name": "data_hunter", "run_id": "r1", "parent_ids": ["root"]}
    trace = [{"node": "data_hunter", "summary": "3 ticks", "status": "ok", "duration_ms": 5}]
    use_graph(
        monkeypatch,
        final_state(),
        [
            {**node, "event": "on_chain_start", "data": {}},
            {**node, "event": "on_chain_end", "data": {"output": {"trace": trace}}},
            {"event": "on_chat_model_stream", "metadata": {"langgraph_node": "synthesizer"}},
        ],
    )
    events: list[tuple[str, dict[str, Any]]] = []

    async def emit(name: str, data: dict[str, Any]) -> None:
        events.append((name, data))
        if name == "token":
            # Already saved, so a visitor who leaves now still finds the analysis.
            assert count_analyses(seeded_match) == 1

    result = await run_analysis(GUEST, request(seeded_match), emit)

    names = [name for name, _ in events]
    assert names == ["started", "node_started", "node_completed", "token", "token", "token"]
    assert events[0][1] == {
        "analysis_id": result.analysis_id,
        "match_id": seeded_match["match_id"],
        "selection": "1x2_home",
        "depth_mode": "deep",
    }
    assert events[2][1]["summary"] == "3 ticks"
    text = "".join(data["text"] for name, data in events if name == "token")
    assert text == result.report["narrative"]
    assert "guaranteed" not in text


async def test_missing_report_becomes_no_signal(
    monkeypatch: pytest.MonkeyPatch, seeded_match: dict[str, Any]
) -> None:
    use_graph(monkeypatch, {"trace": [], "errors": [], "final_report": None})

    result = await run_analysis(GUEST, request(seeded_match))

    assert result.verdict == "NO_SIGNAL"
    assert result.errors == ["graph produced no report"]
    assert load(result.analysis_id).verdict == "NO_SIGNAL"


async def test_mcp_failure_is_reported_and_the_graph_still_runs(
    monkeypatch: pytest.MonkeyPatch, seeded_match: dict[str, Any], mcp: FakeMCP
) -> None:
    use_graph(monkeypatch, final_state(errors=[]))
    mcp.error = TimeoutError("no answer")

    result = await run_analysis(GUEST, request(seeded_match))

    assert result.errors == ["mcp init failed: TimeoutError: no answer"]
    assert mcp.calls == ["init"]


async def test_mcp_can_be_disabled(
    monkeypatch: pytest.MonkeyPatch, seeded_match: dict[str, Any], mcp: FakeMCP
) -> None:
    monkeypatch.setattr(get_settings(), "mcp_server_enabled", False)
    use_graph(monkeypatch, final_state())

    await run_analysis(GUEST, request(seeded_match))

    assert mcp.calls == []


@pytest.mark.parametrize("state", [{}, RuntimeError("graph failed")], ids=["empty", "error"])
async def test_failed_run_stops_mcp_and_saves_nothing(
    monkeypatch: pytest.MonkeyPatch, seeded_match: dict[str, Any], mcp: FakeMCP, state: Any
) -> None:
    use_graph(monkeypatch, state)

    with pytest.raises((AnalysisRunError, RuntimeError)):
        await run_analysis(GUEST, request(seeded_match))

    assert mcp.calls == ["init", "close"]
    assert not analysis_runner.ANALYSIS_LOCK.locked()
    assert count_analyses(seeded_match) == 0


async def test_database_error_does_not_leak_sql(
    monkeypatch: pytest.MonkeyPatch, seeded_match: dict[str, Any]
) -> None:
    use_graph(monkeypatch, final_state(final_report={**REPORT, "verdict": "x" * 40}))

    with pytest.raises(AnalysisRunError) as caught:
        await run_analysis(GUEST, request(seeded_match))

    assert str(caught.value) == "persistence failed: DataError"


async def test_analyses_run_one_at_a_time(
    monkeypatch: pytest.MonkeyPatch, seeded_match: dict[str, Any]
) -> None:
    running = 0
    most = 0

    class SlowGraph(FakeGraph):
        async def ainvoke(self, state: dict[str, Any], config: Any = None) -> dict[str, Any]:
            nonlocal running, most
            running += 1
            most = max(most, running)
            await asyncio.sleep(0.02)
            running -= 1
            return final_state()

    monkeypatch.setattr(analysis_runner, "get_graph", lambda: SlowGraph({}))
    # A new lock, because one that had to wait stays tied to the event loop of its test.
    monkeypatch.setattr(analysis_runner, "ANALYSIS_LOCK", asyncio.Lock())

    await asyncio.gather(*(run_analysis(GUEST, request(seeded_match)) for _ in range(3)))

    assert most == 1
    assert count_analyses(seeded_match) == 3


async def test_real_graph_through_the_api(
    client: httpx.AsyncClient,
    guest_headers: dict[str, str],
    seeded_match: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The mapping fits the events of the real graph. Only the data and the LLM are missing."""

    def no_llm() -> None:
        raise llm.LLMConfigError("GROQ_API_KEY is not set")

    monkeypatch.setattr(llm, "get_deep_llm", no_llm)
    set_mcp_client_for_testing(make_default_mock())

    response = await client.post(
        "/api/v1/analyze/stream",
        json={"match_id": seeded_match["match_id"], "selection": "1x2_home"},
        headers=guest_headers,
    )

    names = [
        line.removeprefix("event: ") for line in response.text.splitlines() if "event: " in line
    ]
    nodes = ["load_user_context", "data_hunter", "quant", "line_analyst", "risk_manager"]
    expected = ["node_started", "node_completed"] * (len(nodes) + 1)
    assert names[: len(expected) + 1] == ["started", *expected]
    assert names[-2:] == ["token", "final"]
    for name in [*nodes, "synthesizer"]:
        assert f'"node": "{name}"' in response.text
    assert count_analyses(seeded_match) == 1
