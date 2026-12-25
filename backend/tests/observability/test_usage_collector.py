from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from app.agents.observability.usage import UsageCollector

MODEL = "openai/gpt-oss-120b"


def result(
    usage: dict[str, int] | None = None, llm_output: Any = None, **metadata: Any
) -> LLMResult:
    message = AIMessage(content="x", usage_metadata=usage, response_metadata=metadata)  # type: ignore[arg-type]
    return LLMResult(generations=[[ChatGeneration(message=message)]], llm_output=llm_output)


USAGE = {"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100}


@pytest.mark.parametrize(
    "response",
    [
        result(USAGE, model_name=MODEL),
        result(USAGE, {"model_name": MODEL}),
        result(
            None,
            {"token_usage": {"prompt_tokens": 1000, "completion_tokens": 100}, "model_name": MODEL},
        ),
    ],
    ids=["message", "message and output", "output only"],
)
def test_formats(response: LLMResult) -> None:
    collector = UsageCollector()
    collector.on_llm_end(response)
    assert collector.to_dict() == {
        "input_tokens": 1000,
        "output_tokens": 100,
        "total_tokens": 1100,
        "calls": 1,
        "model_names": [MODEL],
        "cost_usd_estimate": 0.000401,
    }


def test_calls_are_added_up_with_the_price_of_their_model() -> None:
    collector = UsageCollector()
    collector.on_llm_end(result(USAGE, model_name=MODEL))
    collector.on_llm_end(result(USAGE, model_name="openai/gpt-oss-20b"))
    totals = collector.to_dict()
    assert (totals["calls"], totals["total_tokens"]) == (2, 2200)
    assert totals["model_names"] == [MODEL, "openai/gpt-oss-20b"]
    assert totals["cost_usd_estimate"] == pytest.approx(0.000401 + 0.000206)


@pytest.mark.parametrize(
    "response",
    [None, "text", LLMResult(generations=[]), LLMResult(generations=[[]]), result()],
)
def test_answers_without_usage_are_ignored(response: Any) -> None:
    collector = UsageCollector()
    collector.on_llm_end(response)
    assert collector.to_dict()["calls"] == 0
    assert collector.to_dict()["cost_usd_estimate"] == 0
