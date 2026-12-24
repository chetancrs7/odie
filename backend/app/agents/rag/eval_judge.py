"""A Groq model as the judge of DeepEval metrics. Used by the evals only."""

import os
from typing import Any

from langchain_core.language_models import BaseChatModel

# DeepEval reports usage to its makers unless this is set before the import.
os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "1")

from deepeval.models import DeepEvalBaseLLM  # noqa: E402

from app.agents import llm  # noqa: E402
from app.core.config import get_settings  # noqa: E402


class GroqJudge(DeepEvalBaseLLM):
    """Passes DeepEval's prompts to the judge model from `llm.py`."""

    def __init__(self, model: BaseChatModel | None = None) -> None:
        self._model = model or llm.get_judge_llm()
        super().__init__(get_settings().groq_model_judge)

    def load_model(self, *args: Any, **kwargs: Any) -> Any:
        return self._model

    def generate(self, prompt: str) -> str:
        return str(self._model.invoke(prompt).content)

    async def a_generate(self, prompt: str) -> str:
        return str((await self._model.ainvoke(prompt)).content)

    def get_model_name(self, *args: Any, **kwargs: Any) -> str:
        return get_settings().groq_model_judge
