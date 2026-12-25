import pytest

from app.agents.observability.cost import DEFAULT_PRICING, GROQ_PRICING_PER_MILLION, estimate_cost
from app.core.config import get_settings


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("openai/gpt-oss-120b", 1.04),
        ("openai/gpt-oss-20b", 0.53),
        ("llama-3.3-70b-versatile", 1.38),
        ("llama-3.1-8b-instant", 0.13),
        ("openai/gpt-oss-20b-2026-01", 0.53),
        ("unknown", 1.38),
        ("", 1.38),
        (None, 1.38),
    ],
)
def test_price_of_a_million_tokens_each(model: str | None, expected: float) -> None:
    assert estimate_cost(model, 1_000_000, 1_000_000) == pytest.approx(expected)


def test_small_counts_are_rounded_to_6_decimals() -> None:
    assert estimate_cost("openai/gpt-oss-120b", 1000, 100) == 0.000401


@pytest.mark.parametrize("tokens", [None, 0, -5])
def test_missing_counts_are_free(tokens: int | None) -> None:
    assert estimate_cost("openai/gpt-oss-120b", tokens, tokens) == 0


def test_configured_models_have_a_price() -> None:
    defaults = type(get_settings()).model_fields
    for name in ("groq_model_deep", "groq_model_quick", "groq_model_judge"):
        assert defaults[name].default in GROQ_PRICING_PER_MILLION


def test_unknown_models_are_not_underestimated() -> None:
    for kind, price in DEFAULT_PRICING.items():
        assert price >= max(pricing[kind] for pricing in GROQ_PRICING_PER_MILLION.values())
