"""Tests for the trace, the usage and the log line of `run_analysis`, without a database."""

import logging
from typing import Any
from uuid import uuid4

import pytest
from langchain_core.language_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langgraph.graph import END, START, StateGraph

from app.agents.state import OdyxState
from app.api.v1.schemas import AnalyzeRequest
from app.core.auth import Principal
from app.core.context import get_analysis_id
from app.services import analysis_runner
from app.services.analysis_runner import AnalysisRunError, run_analysis
from tests.api.conftest import REPORT
from tests.observability.conftest import FakeLangfuse

USER = Principal(subject="secret-user", is_guest=False, roles=["user"], token_type="oidc")


@pytest.fixture
def saved(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    """Replace the graph by one with a single LLM call, and record what would be saved."""

    async def writer(state: OdyxState) -> dict[str, Any]:
        message = AIMessage(
            content="x",
            usage_metadata={"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100},
            response_metadata={"model_name": "openai/gpt-oss-120b"},
        )
        await FakeMessagesListChatModel(responses=[message]).ainvoke("hi")
        logging.getLogger("node").info("in node %s", get_analysis_id())
        return {"final_report": REPORT}

    async def nothing() -> None:
        return None

    builder = StateGraph(OdyxState)
    builder.add_node("synthesizer", writer)
    builder.add_edge(START, "synthesizer")
    builder.add_edge("synthesizer", END)
    graph = builder.compile()
    calls: list[tuple[Any, ...]] = []
    monkeypatch.setattr(analysis_runner, "get_graph", lambda: graph)
    monkeypatch.setattr(analysis_runner, "init_mcp_client", nothing)
    monkeypatch.setattr(analysis_runner, "close_mcp_client", nothing)
    monkeypatch.setattr(analysis_runner, "TOKEN_EVENT_PAUSE_SECONDS", 0)
    monkeypatch.setattr(analysis_runner, "_persist_analysis", lambda *args: calls.append(args))
    return calls


def payload() -> AnalyzeRequest:
    return AnalyzeRequest.model_validate({"match_id": str(uuid4()), "selection": "1x2_home"})


async def ignore(*_: Any) -> None:
    return None


@pytest.mark.parametrize("emit", [None, ignore], ids=["plain", "stream"])
async def test_trace_usage_and_log_line(
    saved: list[tuple[Any, ...]],
    fake_langfuse: FakeLangfuse,
    caplog: pytest.LogCaptureFixture,
    emit: Any,
) -> None:
    with caplog.at_level(logging.INFO):
        result = await run_analysis(USER, payload(), emit)

    [root] = [span for span in fake_langfuse.spans if span.options["name"] == "odie.analysis"]
    trace_id = result.analysis_id.replace("-", "")
    assert root.options["trace_context"] == {"trace_id": trace_id}
    [update] = root.updates
    assert update["output"] == {"verdict": "VALUE", "confidence": 0.72, "ev_pct": 3.4}
    assert update["metadata"]["usage"]["total_tokens"] == 1100
    assert "secret-user" not in str(root.options) + str(root.updates)

    [args] = saved
    assert args[-1] == 0.000401
    assert args[3]["meta"]["usage"]["cost_usd_estimate"] == 0.000401
    [line] = [r.getMessage() for r in caplog.records if r.name == "odie.analysis"]
    assert line.startswith(f"analysis_id={result.analysis_id} match_id=")
    assert "input_tokens=1000 output_tokens=100 cost_usd=0.000401" in line
    assert line.endswith(f"langfuse_trace_id={trace_id}")
    assert f"in node {result.analysis_id}" in caplog.text
    assert get_analysis_id() is None


async def test_disabled(saved: list[tuple[Any, ...]], caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, "odie.analysis"):
        await run_analysis(USER, payload())
    assert caplog.messages[-1].endswith("langfuse_trace_id=disabled")
    assert saved[0][-1] == 0.000401


async def test_broken_langfuse_changes_nothing(
    saved: list[tuple[Any, ...]], fake_langfuse: FakeLangfuse
) -> None:
    fake_langfuse.broken = True
    result = await run_analysis(USER, payload())
    assert result.verdict == "VALUE" and len(saved) == 1


async def test_failed_save_clears_the_analysis_id(
    saved: list[tuple[Any, ...]], fake_langfuse: FakeLangfuse, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: Any) -> None:
        raise AnalysisRunError("not saved")

    monkeypatch.setattr(analysis_runner, "_persist_analysis", fail)
    with pytest.raises(AnalysisRunError):
        await run_analysis(USER, payload())
    assert get_analysis_id() is None
    assert fake_langfuse.spans[0].closed
