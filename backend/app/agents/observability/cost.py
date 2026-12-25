"""Estimates what the tokens of an LLM call cost.

The prices are public list prices in USD per million tokens and can change at any time, so the
result is an estimate. Future work: read them from the settings.
"""

# The gpt-oss prices are from https://console.groq.com/docs/models on 2026-12-26. The Llama
# models are not used by default; their prices are older.
GROQ_PRICING_PER_MILLION: dict[str, dict[str, float]] = {
    "openai/gpt-oss-120b": {"input": 0.33, "output": 0.71},
    "openai/gpt-oss-20b": {"input": 0.17, "output": 0.36},
    "llama-3.3-70b-versatile": {"input": 0.59, "output": 0.79},
    "llama-3.1-8b-instant": {"input": 0.05, "output": 0.08},
    "llama-3.1-70b-versatile": {"input": 0.59, "output": 0.79},
    "llama3-70b-8192": {"input": 0.59, "output": 0.79},
    "llama3-8b-8192": {"input": 0.05, "output": 0.08},
}
# For unknown models. As high as the highest known price, to rather overestimate.
DEFAULT_PRICING = {"input": 0.59, "output": 0.79}


def _pricing_for(model_name: str | None) -> dict[str, float]:
    if not model_name:
        return DEFAULT_PRICING
    if model_name in GROQ_PRICING_PER_MILLION:
        return GROQ_PRICING_PER_MILLION[model_name]
    # A dated version such as `<model>-2026-01`. The longest match is the most specific one.
    matches = [name for name in GROQ_PRICING_PER_MILLION if model_name.startswith(name)]
    return GROQ_PRICING_PER_MILLION[max(matches, key=len)] if matches else DEFAULT_PRICING


def estimate_cost(
    model_name: str | None, input_tokens: int | None, output_tokens: int | None
) -> float:
    """Return the cost in USD. Missing or negative counts are 0."""
    pricing = _pricing_for(model_name)
    cost = (
        max(input_tokens or 0, 0) * pricing["input"]
        + max(output_tokens or 0, 0) * pricing["output"]
    )
    return round(cost / 1_000_000, 6)
