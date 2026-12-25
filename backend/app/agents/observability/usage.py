"""Counts the tokens of the LLM calls of one run."""

from typing import Any

from langchain_core.callbacks import BaseCallbackHandler

from app.agents.observability.cost import estimate_cost


class UsageCollector(BaseCallbackHandler):
    """A LangChain callback that adds up tokens and estimated cost. Use a new one per run."""

    # Called directly instead of in a thread, so that parallel calls cannot get in each other's
    # way and everything is counted when the run ends.
    run_inline = True

    def __init__(self) -> None:
        self.input_tokens = 0
        self.output_tokens = 0
        self.calls = 0
        self.model_names: set[str] = set()
        self.cost_usd_estimate = 0.0

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        try:
            input_tokens, output_tokens, model = _extract(response)
        except Exception:
            # An answer in an unknown format must not stop the analysis.
            return
        if input_tokens is None and output_tokens is None:
            return
        self.calls += 1
        self.input_tokens += input_tokens or 0
        self.output_tokens += output_tokens or 0
        if model:
            self.model_names.add(model)
        self.cost_usd_estimate += estimate_cost(model, input_tokens, output_tokens)

    def to_dict(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.input_tokens + self.output_tokens,
            "calls": self.calls,
            "model_names": sorted(self.model_names),
            "cost_usd_estimate": round(self.cost_usd_estimate, 6),
        }


def _extract(response: Any) -> tuple[int | None, int | None, str | None]:
    """Return the input tokens, the output tokens and the model of an LLMResult.

    Not every integration reports them in the same place. The counts are None if there are none.
    """
    output = getattr(response, "llm_output", None) or {}
    model = output.get("model_name") or output.get("model")

    generations = getattr(response, "generations", None) or [[]]
    message = getattr(generations[0][0], "message", None) if generations[0] else None
    if message is not None:
        metadata = getattr(message, "response_metadata", None) or {}
        model = model or metadata.get("model_name") or metadata.get("model")
        usage = getattr(message, "usage_metadata", None)
        if usage:
            return int(usage["input_tokens"]), int(usage["output_tokens"]), model

    usage = output.get("token_usage") or output.get("usage")
    if usage:
        return int(usage["prompt_tokens"]), int(usage["completion_tokens"]), model
    return None, None, None
