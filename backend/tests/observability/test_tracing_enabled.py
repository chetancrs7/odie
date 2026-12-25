"""Tests with a fake client, and with the real SDK writing to memory instead of a server."""

from collections.abc import Callable, Iterator
from functools import partial
from typing import Any, TypedDict
from uuid import uuid4

import pytest
from langchain_core.language_models import FakeListChatModel
from langgraph.graph import END, START, StateGraph
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.agents.observability import (
    analysis_trace,
    create_callback_handler,
    get_langfuse,
    langfuse_client,
    mcp_span,
    score_analysis,
    shutdown_langfuse,
)
from tests.observability.conftest import FakeLangfuse

ANALYSIS_ID = "12345678-1234-4234-8234-123456789abc"
TRACE_ID = "12345678123442348234123456789abc"


def test_root_span(fake_langfuse: FakeLangfuse) -> None:
    with analysis_trace(ANALYSIS_ID, metadata={"selection": "1x2_home"}) as trace:
        trace.update(output={"verdict": "VALUE"})
    [span] = fake_langfuse.spans
    assert trace.id == TRACE_ID
    assert span.options == {
        "name": "odie.analysis",
        "trace_context": {"trace_id": TRACE_ID},
        "metadata": {"analysis_id": ANALYSIS_ID, "selection": "1x2_home"},
    }
    assert span.updates == [{"output": {"verdict": "VALUE"}}]
    assert span.closed


def test_errors_of_the_body_close_the_span_and_are_raised(fake_langfuse: FakeLangfuse) -> None:
    error = ValueError("body")
    with pytest.raises(ValueError) as caught, analysis_trace(ANALYSIS_ID):
        raise error
    assert caught.value is error
    assert fake_langfuse.spans[0].error is error


def test_broken_langfuse_is_ignored(fake_langfuse: FakeLangfuse) -> None:
    fake_langfuse.broken = True
    done = False
    with analysis_trace(ANALYSIS_ID) as trace, mcp_span("get_match_info") as span:
        trace.update(output=1)
        span.update(output=1)
        done = True
    score_analysis(ANALYSIS_ID, "useful", 1)
    assert done and trace.id == TRACE_ID


def test_tool_calls_outside_of_an_analysis_are_not_traced(fake_langfuse: FakeLangfuse) -> None:
    with mcp_span("get_match_info"):
        pass
    assert fake_langfuse.spans == []


def test_scores(fake_langfuse: FakeLangfuse) -> None:
    score_analysis(ANALYSIS_ID, "useful", 1, comment="yes", source="u1")
    score_analysis(ANALYSIS_ID, "useful", 0, source="u1")
    score_analysis(ANALYSIS_ID, "useful", 0, source="u2")
    score_analysis(ANALYSIS_ID, "useful", None)
    first, changed, other_user = fake_langfuse.scores
    assert (first["trace_id"], first["name"], first["value"], first["comment"]) == (
        TRACE_ID,
        "useful",
        1.0,
        "yes",
    )
    assert first["score_id"] == changed["score_id"] != other_user["score_id"]
    assert "u1" not in str(first)


@pytest.fixture
def exported(
    configure: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[], dict[str, ReadableSpan]]]:
    """Use the real SDK. Returns a function that returns the finished spans by name."""
    from langfuse import Langfuse

    exporter = InMemorySpanExporter()
    client_class = partial(Langfuse, span_exporter=exporter, tracer_provider=TracerProvider())
    monkeypatch.setattr(langfuse_client, "_import_langfuse_class", lambda: client_class)
    # The SDK keeps one client per key.
    configure(langfuse_public_key=f"pk-{uuid4()}")

    def spans() -> dict[str, ReadableSpan]:
        get_langfuse().flush()
        return {span.name: span for span in exporter.get_finished_spans()}

    yield spans
    shutdown_langfuse()


class State(TypedDict, total=False):
    user_id: str
    answer: str


async def test_real_sdk_nests_nodes_llm_calls_and_tools(
    exported: Callable[[], dict[str, ReadableSpan]],
) -> None:
    async def node(state: State) -> dict[str, Any]:
        with mcp_span("get_match_info", {"args": {"match_id": "m1"}}) as span:
            span.update(output={"ok": True})
        answer = await FakeListChatModel(responses=["hello"]).ainvoke("hi")
        return {"answer": answer.content}

    builder = StateGraph(State)
    builder.add_node("writer", node)
    builder.add_edge(START, "writer")
    builder.add_edge("writer", END)
    graph = builder.compile()

    with analysis_trace(ANALYSIS_ID, metadata={"depth_mode": "fast"}):
        config: Any = {"callbacks": [create_callback_handler()]}
        await graph.ainvoke({"user_id": "secret-user"}, config=config)

    spans = exported()

    def parent(name: str) -> int | None:
        found = spans[name].parent
        return found.span_id if found else None

    def span_id(name: str) -> int:
        context = spans[name].context
        assert context is not None and f"{context.trace_id:032x}" == TRACE_ID
        return context.span_id

    assert parent("LangGraph") == span_id("odie.analysis")
    assert parent("writer") == span_id("LangGraph")
    assert parent("FakeListChatModel") == span_id("writer")
    assert parent("mcp.get_match_info") == span_id("writer")
    attributes = str([dict(span.attributes or {}) for span in spans.values()])
    assert "[redacted]" in attributes and "secret-user" not in attributes


def test_real_sdk_marks_errors(exported: Callable[[], dict[str, ReadableSpan]]) -> None:
    with pytest.raises(ValueError), analysis_trace(ANALYSIS_ID):
        raise ValueError("body")
    assert "ERROR" in str(dict(exported()["odie.analysis"].attributes or {})) or (
        exported()["odie.analysis"].status.status_code.name == "ERROR"
    )
