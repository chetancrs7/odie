"""Tests for the event format and the mapping of graph events."""

from typing import Any

import pytest

from app.api.v1.sse import format_sse
from app.services.analysis_runner import NODE_LABELS, EventMapper, split_narrative


def test_format_sse() -> None:
    assert format_sse("node_completed", {"a": 1}) == 'event: node_completed\ndata: {"a": 1}\n\n'


def test_format_sse_keeps_data_on_one_line() -> None:
    assert format_sse("token", {"text": "é\nb"}) == 'event: token\ndata: {"text": "é\\nb"}\n\n'


def node_event(kind: str, output: Any = None, **changes: Any) -> dict[str, Any]:
    return {
        "event": kind,
        "name": "quant",
        "run_id": "r1",
        "parent_ids": ["root"],
        "data": {"output": output},
        **changes,
    }


def test_node_start_and_end() -> None:
    mapper = EventMapper("id")
    trace = [
        {"node": "data_hunter", "summary": "other"},
        {"node": "quant", "summary": "p=0.5", "status": "ok", "duration_ms": 12},
    ]

    assert mapper.handle(node_event("on_chain_start")) == [
        ("node_started", {"node": "quant", "label": NODE_LABELS["quant"]})
    ]
    assert mapper.handle(node_event("on_chain_end", {"trace": trace})) == [
        ("node_completed", {"node": "quant", "duration_ms": 12, "status": "ok", "summary": "p=0.5"})
    ]


def test_repeated_start_is_ignored() -> None:
    mapper = EventMapper("id")
    mapper.handle(node_event("on_chain_start"))

    assert mapper.handle(node_event("on_chain_start")) == []


@pytest.mark.parametrize("output", [None, "text", {}, {"trace": None}, {"trace": ["x"]}], ids=str)
def test_node_end_without_trace(output: Any) -> None:
    [(name, data)] = EventMapper("id").handle(node_event("on_chain_end", output))

    assert name == "node_completed"
    assert data == {"node": "quant", "duration_ms": 0, "status": "ok", "summary": "done"}


@pytest.mark.parametrize("parent_ids", [[], None])
def test_output_of_the_graph_is_kept(parent_ids: list[str] | None) -> None:
    mapper = EventMapper("id")
    event = node_event("on_chain_end", {"verdict": 1}, name="LangGraph", parent_ids=parent_ids)

    assert mapper.handle(event) == []
    assert mapper.final_state == {"verdict": 1}


def test_output_of_inner_steps_is_not_the_final_state() -> None:
    mapper = EventMapper("id")
    mapper.handle(node_event("on_chain_end", {"a": 1}, name="RunnableSequence"))
    mapper.handle(node_event("on_chain_end", {"a": 1}, parent_ids=[]))

    assert mapper.final_state is None


@pytest.mark.parametrize(
    "event",
    [
        None,
        {},
        {"event": "on_chain_end"},
        {"event": "on_chain_end", "data": "x"},
        {"name": "quant"},
        # LLM output has not passed the guardrails yet.
        {"event": "on_chat_model_stream", "metadata": {"langgraph_node": "synthesizer"}},
    ],
    ids=str,
)
def test_other_events_are_ignored(event: Any) -> None:
    assert EventMapper("id").handle(event) == []


@pytest.mark.parametrize("text", ["", "word", "## A\n\nOne two  three four five\nsix. "])
def test_split_narrative_loses_nothing(text: str) -> None:
    pieces = split_narrative(text)

    assert "".join(pieces) == text
    assert all(len(piece.split()) <= 4 for piece in pieces)
