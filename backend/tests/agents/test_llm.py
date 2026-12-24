"""Tests for the LLM factory, against a mocked Groq API."""

import json

import httpx
import pytest
import respx
from pydantic import SecretStr

from app.agents import llm
from app.agents.schemas import MovementVerdict
from app.core.config import get_settings

URL = "https://api.groq.com/openai/v1/chat/completions"
ANSWER = {
    "type": "news",
    "direction": "home",
    "confidence": 0.6,
    "reasoning": "x" * 700,
    "citations": ["news:0"],
}


def completion(content: str) -> httpx.Response:
    message = {"role": "assistant", "content": content}
    return httpx.Response(
        200,
        json={
            "id": "1",
            "object": "chat.completion",
            "created": 0,
            "model": "test",
            "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        },
    )


@pytest.fixture
def api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr("test-key"))


def test_missing_key_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr("replace_me"))
    for get_llm in (llm.get_deep_llm, llm.get_quick_llm, llm.get_judge_llm):
        with pytest.raises(llm.LLMConfigError, match="GROQ_API_KEY"):
            get_llm()


@respx.mock
async def test_ask_sends_the_schema_and_parses_the_answer(api_key: None) -> None:
    route = respx.post(URL).mock(return_value=completion(json.dumps(ANSWER)))
    verdict = await llm.ask(llm.get_deep_llm(), MovementVerdict, "Why did it move?")
    assert verdict.type == "news"
    assert len(verdict.reasoning) == 600

    request = json.loads(route.calls.last.request.content)
    assert request["model"] == get_settings().groq_model_deep
    assert request["reasoning_effort"] == "low"
    assert request["response_format"]["type"] == "json_schema"
    assert request["messages"][0]["content"] == "Why did it move?"


@respx.mock
async def test_ask_raises_on_an_invalid_answer(api_key: None) -> None:
    respx.post(URL).mock(return_value=completion(json.dumps({**ANSWER, "type": "magic"})))
    with pytest.raises(ValueError, match="magic"):
        await llm.ask(llm.get_quick_llm(), MovementVerdict, "Why did it move?")
