"""Tests that tokens and cost are saved with an analysis."""

from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from app.services import analysis_runner
from app.services.analysis_runner import run_analysis
from tests.api.test_runner_persistence import GUEST, FakeGraph, final_state, load, mcp, request

pytestmark = pytest.mark.db

__all__ = ["mcp"]  # a fixture that replaces the MCP server


class GraphWithUsage(FakeGraph):
    """Reports `calls` LLM calls of 100,000 + 10,000 tokens to the callbacks."""

    def __init__(self, calls: int) -> None:
        super().__init__(final_state())
        self.calls = calls

    async def ainvoke(self, state: dict[str, Any], config: Any = None) -> dict[str, Any]:
        message = AIMessage(
            content="x",
            usage_metadata={
                "input_tokens": 100_000,
                "output_tokens": 10_000,
                "total_tokens": 110_000,
            },
            response_metadata={"model_name": "openai/gpt-oss-120b"},
        )
        for _ in range(self.calls):
            for callback in config["callbacks"]:
                result = LLMResult(generations=[[ChatGeneration(message=message)]])
                callback.on_llm_end(result, run_id=uuid4())
        return await super().ainvoke(state)


@pytest.mark.parametrize(
    ("calls", "token_cost", "tokens"), [(2, Decimal("0.0802"), 220_000), (0, None, 0)]
)
async def test_cost_and_usage_are_saved(
    monkeypatch: pytest.MonkeyPatch,
    seeded_match: dict[str, Any],
    calls: int,
    token_cost: Decimal | None,
    tokens: int,
) -> None:
    monkeypatch.setattr(analysis_runner, "get_graph", lambda: GraphWithUsage(calls))
    result = await run_analysis(GUEST, request(seeded_match))
    row = load(result.analysis_id)
    assert row.token_cost == token_cost
    usage = row.report_json["meta"]["usage"]
    assert (usage["calls"], usage["total_tokens"]) == (calls, tokens)
