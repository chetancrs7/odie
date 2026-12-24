"""Tests of the eval on its committed dataset, without a database, network or LLM."""

import json
from typing import Any

import pytest

from app.agents.nodes import line_analyst, quant
from app.agents.rag.retrieve import retrieve_with_settings
from app.core.config import get_settings
from scripts import eval_rag
from tests.agents.fake_llm import FakeStructuredLLM
from tests.agents.mock_mcp import MockMCPClient, make_related_news

if not eval_rag.DEFAULT_DATASET.exists():
    pytest.skip("no dataset; run make build-rag-dataset", allow_module_level=True)

ITEMS = eval_rag.load_dataset(eval_rag.DEFAULT_DATASET, 100)


@pytest.fixture(autouse=True)
def no_model(monkeypatch: pytest.MonkeyPatch, mcp_client: MockMCPClient) -> None:
    """Use the quant fallback, and give the search something to find."""
    monkeypatch.setattr(quant, "_get_model", lambda: None)
    mcp_client.related_news = [make_related_news(50)]


def test_dataset_is_complete() -> None:
    assert len(ITEMS) >= 8
    for item in ITEMS:
        assert item["expected_precedent_ids"]
        assert item["expected_news_ids"]
        assert len(item["expected_precedent_ids"]) < item["precedent_pool"]


@pytest.mark.parametrize("item", ITEMS[:3], ids=lambda item: item["match_id"][:8])
async def test_pipeline_on_dataset(
    item: dict[str, Any], mcp_client: MockMCPClient, fake_llm: FakeStructuredLLM
) -> None:
    state = await eval_rag.load_state(item)
    found = await retrieve_with_settings(mcp_client, state)
    assert found["precedents"] and found["related_news"]
    assert found["errors"] == []
    assert found["stats"]["precedents_kept"] == 2

    # Every citation points to an item that was retrieved.
    update = await line_analyst.run(state)
    cited = {"news": state["news_items"], "related_news": found["related_news"]}
    cited["precedent"] = found["precedents"]
    assert update["citation_objects"]
    for citation in update["citation_objects"]:
        original = cited[citation["kind"]][citation["index"]]
        key = "summary" if citation["kind"] == "precedent" else "title"
        assert citation[key] == original[key]


def result(hit: bool, faithfulness: float | None = None) -> dict[str, Any]:
    item = {"expected_precedent_ids": [1], "precedent_pool": 4}
    item |= {"expected_news_ids": [7], "news_pool": 10}
    found = {"precedents": [{"id": 1 if hit else 2}, {"id": 3}], "related_news": []}
    scores = {"notes": "n", **eval_rag.retrieval_scores(item, found)}
    if faithfulness is not None:
        scores |= {"faithfulness": faithfulness, "answer_relevancy": 0.9}
    return scores


def test_summary() -> None:
    summary = eval_rag.summarize([result(True), result(False)])
    assert summary["hit@k_precedents"] == 0.5
    assert summary["precision_precedents"] == 0.25
    assert summary["random_precision_precedents"] == 0.25
    assert summary["returned_news"] == 0
    assert eval_rag.failures(summary) == []


def test_failures() -> None:
    assert "no item" in eval_rag.failures(eval_rag.summarize([result(False)]))[0]
    good, bad = result(True, faithfulness=1.0), result(True, faithfulness=0.3)
    assert "faithfulness" in eval_rag.failures(eval_rag.summarize([good, bad]))[0]
    assert eval_rag.failures(eval_rag.summarize([good])) == []


def test_cli_prints_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def fake_evaluate(items: list[dict[str, Any]], with_llm: bool) -> list[dict[str, Any]]:
        assert (len(items), with_llm) == (2, False)
        return [result(True), result(True)]

    monkeypatch.setattr(eval_rag, "evaluate", fake_evaluate)
    assert eval_rag.main(["--max-items", "2", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["items"] == 2


def test_cli_needs_a_key_for_the_llm(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    key = type(get_settings().groq_api_key)("")
    monkeypatch.setattr(get_settings(), "groq_api_key", key)
    assert eval_rag.main(["--with-llm"]) == 1
    assert "GROQ_API_KEY" in capsys.readouterr().err
