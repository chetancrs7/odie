"""The LLMs that the nodes use.

This is the only place that creates ChatGroq. Nodes call `llm.get_deep_llm()` through the
module, so tests can replace these functions, and send every prompt through `ask()`.
"""

from typing import TypeVar

from langchain_core.language_models import BaseChatModel
from langchain_groq import ChatGroq
from pydantic import BaseModel

from app.core.config import get_settings

Schema = TypeVar("Schema", bound=BaseModel)


class LLMConfigError(Exception):
    """Raised when an LLM is needed but no API key is configured."""


def _create(
    model: str, temperature: float, max_tokens: int, timeout: int, max_retries: int = 2
) -> BaseChatModel:
    settings = get_settings()
    api_key = settings.groq_api_key
    if api_key.get_secret_value() in ("", "replace_me"):
        raise LLMConfigError("GROQ_API_KEY is not set")
    return ChatGroq(
        model_name=model,
        api_key=api_key,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout,
        max_retries=max_retries,
        reasoning_effort=settings.groq_reasoning_effort,
    )


def get_deep_llm(override: BaseChatModel | None = None) -> BaseChatModel:
    """Return the larger model, for the analysis nodes."""
    settings = get_settings()
    return override or _create(
        settings.groq_model_deep,
        settings.groq_temperature_deep,
        settings.groq_max_tokens_deep,
        settings.groq_timeout_seconds,
    )


def get_quick_llm(override: BaseChatModel | None = None) -> BaseChatModel:
    """Return the small, fast model, for quick mode."""
    settings = get_settings()
    return override or _create(
        settings.groq_model_quick,
        settings.groq_temperature_quick,
        settings.groq_max_tokens_quick,
        settings.groq_timeout_seconds_quick,
    )


def get_judge_llm(override: BaseChatModel | None = None) -> BaseChatModel:
    """Return the model that grades answers in the evals. Not used by the graph."""
    settings = get_settings()
    return override or _create(
        settings.groq_model_judge,
        0,
        settings.groq_max_tokens_deep,
        settings.groq_timeout_seconds,
        # An eval makes many calls in a row and soon meets the rate limit of the free tier.
        max_retries=8,
    )


async def ask(model: BaseChatModel, schema: type[Schema], prompt: str) -> Schema:
    """Send a prompt and return the answer as an instance of `schema`. Raises on any failure."""
    # Groq recommends json_schema over tool calling for structured answers from these models.
    structured = model.with_structured_output(schema, method="json_schema")
    answer = await structured.ainvoke(prompt)
    if not isinstance(answer, schema):
        raise TypeError(f"expected {schema.__name__}, got {type(answer).__name__}")
    return answer
