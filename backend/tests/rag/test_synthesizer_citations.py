"""Tests for the citations in the final report."""

from typing import Any

from app.agents.nodes import synthesizer
from app.agents.state import OdyxState
from tests.agents.fake_llm import FakeStructuredLLM


def precedent() -> dict[str, Any]:
    return {
        "kind": "precedent",
        "index": 1,
        "summary": "Steam move",
        "movement_type": "sharp",
        "league": "EPL",
        "similarity": 0.41,
    }


async def test_synthesizer_uses_citation_objects(
    state: OdyxState, fake_llm: FakeStructuredLLM
) -> None:
    state["citation_objects"] = [precedent()]
    result = await synthesizer.run(state)
    assert result["final_report"]["citations"] == [precedent()]
    # The markers in the narrative count from 1 and do not depend on the index.
    assert '[1] {"kind": "precedent", "index": 1' in fake_llm.prompts[0]


async def test_synthesizer_falls_back_when_citation_objects_empty(
    state: OdyxState, fake_llm: FakeStructuredLLM
) -> None:
    state["movement_analysis"] = {"type": "news", "citations": ["news:0", "news:7"]}
    result = await synthesizer.run(state)
    (citation,) = result["final_report"]["citations"]
    assert (citation["kind"], citation["title"]) == ("news", "Chelsea striker ruled out")


async def test_synthesizer_without_citations(state: OdyxState, fake_llm: FakeStructuredLLM) -> None:
    result = await synthesizer.run(state)
    assert result["final_report"]["citations"] == []


async def test_synthesizer_output_citations_is_a_copy(
    state: OdyxState, fake_llm: FakeStructuredLLM
) -> None:
    state["citation_objects"] = [precedent()]
    result = await synthesizer.run(state)
    result["final_report"]["citations"][0]["summary"] = "changed"
    assert state["citation_objects"] == [precedent()]
