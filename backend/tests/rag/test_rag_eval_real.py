"""Grade real answers with a real judge. Needs RUN_RAG_EVAL=1, a Groq key and a seeded database."""

import os

import pytest

from app.core.config import get_settings
from scripts import eval_rag

pytestmark = [
    pytest.mark.rag_eval,
    pytest.mark.skipif(os.getenv("RUN_RAG_EVAL") != "1", reason="RUN_RAG_EVAL is not 1"),
    pytest.mark.skipif(
        get_settings().groq_api_key.get_secret_value() in ("", "replace_me"),
        reason="GROQ_API_KEY is not set",
    ),
]

# Each item takes about 8 calls, and the free tier allows few per minute.
MAX_ITEMS = 3


async def test_faithfulness(db_available: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "rag_rerank_enabled", True)
    items = eval_rag.load_dataset(eval_rag.DEFAULT_DATASET, MAX_ITEMS)
    summary = eval_rag.summarize(await eval_rag.evaluate(items, with_llm=True))
    print(summary)
    assert summary["faithfulness"] >= get_settings().rag_faithfulness_threshold
