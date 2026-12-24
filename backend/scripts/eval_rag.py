"""Evaluate the retrieval, and optionally the line analyst's answers.

Usage: python -m scripts.eval_rag [--dataset evals/rag_dataset.json] [--max-items 10]
           [--json] [--with-llm]

Without --with-llm no LLM is called. For every dataset item it runs the same steps as the
graph and compares the results with the expected ones:

- hit@k: whether at least one result is correct
- precision: the share of correct results, next to the share that random picks would have

With --with-llm the line analyst also runs, and a Groq model grades its reasoning with
DeepEval: faithfulness (nothing contradicts the context) and answer relevancy. This makes
about 8 calls per item, so the free tier's rate limit slows it down. If the scores vary a lot
between runs, set GROQ_MODEL_JUDGE to a larger model.

Exits 1 if no item has a correct precedent, if a search failed, if the dataset does not match
the database, or if the mean faithfulness is below RAG_FAITHFULNESS_THRESHOLD.
"""

import argparse
import asyncio
import io
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from statistics import fmean
from typing import Any

from app.agents.nodes import data_hunter, line_analyst, quant
from app.agents.nodes._base import match_label, movement_text, state_movement, to_json
from app.agents.rag.query import build_precedent_query
from app.agents.rag.retrieve import retrieve_with_settings
from app.agents.state import OdyxState, new_state
from app.core.config import get_settings
from app.mcp_server.client import close_mcp_client, get_mcp_client, init_mcp_client

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = BACKEND_DIR / get_settings().rag_eval_dataset_path
RELEVANCY_THRESHOLD = 0.7


class EvalError(Exception):
    """Raised when an item cannot be evaluated."""


def load_dataset(path: Path, max_items: int) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return items[:max_items]


async def load_state(item: dict[str, Any]) -> OdyxState:
    """Return the state that line_analyst would get. Needs the shared MCP client."""
    state = new_state(item["match_id"], item["selection"])
    for node in (data_hunter, quant):
        state.update(await node.run(state))  # type: ignore[typeddict-item]
    if state["match_info"] is None:
        reason = "; ".join(state["errors"])
        raise EvalError(f"{reason} (does the dataset match the database?)")
    return state


def _score(results: list[dict[str, Any]], expected: list[int], pool: int) -> dict[str, Any]:
    correct = sum(result["id"] in expected for result in results)
    return {
        "returned": len(results),
        "hit": correct > 0,
        "precision": correct / len(results) if results else 0.0,
        "random_precision": len(expected) / pool,
    }


def retrieval_scores(item: dict[str, Any], found: dict[str, Any]) -> dict[str, Any]:
    """Compare what was found with the labels of a dataset item."""
    return {
        "precedents": _score(
            found["precedents"], item["expected_precedent_ids"], item["precedent_pool"]
        ),
        "news": _score(found["related_news"], item["expected_news_ids"], item["news_pool"]),
    }


def judge_context(state: OdyxState) -> list[str]:
    """Return the facts that the line analyst's reasoning can be based on.

    Besides the retrieved items these are the odds, the model's probabilities and the match's
    own news. Without them, a precedent's odds could seem to contradict the current ones.
    """
    return [
        f"Match: {match_label(state)}. Selection: {state['selection']}. "
        f"Its odds: {movement_text(state_movement(state))}.",
        f"Model probabilities: {to_json(state['quant_baseline'])}",
        *(f"News about this match: {item['title']}" for item in state["news_items"]),
        *(f"News about another match: {item['title']}" for item in state["related_news"]),
        *(f"Past movement of another match: {item['summary']}" for item in state["precedents"]),
    ]


async def grade_answer(state: OdyxState) -> dict[str, float]:
    """Return the DeepEval scores of the line analyst's reasoning."""
    # Before deepeval, because it turns DeepEval's telemetry off.
    from app.agents.rag.eval_judge import GroqJudge  # isort: skip
    from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric
    from deepeval.test_case import LLMTestCase

    judge = GroqJudge()
    analysis = state["movement_analysis"] or {}
    case = LLMTestCase(
        input=build_precedent_query(state),
        actual_output=analysis["reasoning"],
        retrieval_context=judge_context(state),
    )
    threshold = get_settings().rag_faithfulness_threshold
    # One call at a time, because of the rate limit.
    faithfulness = FaithfulnessMetric(threshold=threshold, model=judge, async_mode=False)
    relevancy = AnswerRelevancyMetric(threshold=RELEVANCY_THRESHOLD, model=judge, async_mode=False)
    return {
        "faithfulness": await faithfulness.a_measure(case, _show_indicator=False),
        "answer_relevancy": await relevancy.a_measure(case, _show_indicator=False),
    }


async def evaluate_item(item: dict[str, Any], with_llm: bool) -> dict[str, Any]:
    state = await load_state(item)
    if with_llm:
        update = await line_analyst.run(state)
        # Citations that were dropped are the LLM's mistake, not a failure of the eval.
        failed = [error for error in update.get("errors", []) if "invalid citations" not in error]
        state.update(update)  # type: ignore[typeddict-item]
        found = {"precedents": state["precedents"], "related_news": state["related_news"]}
    else:
        found = await retrieve_with_settings(await get_mcp_client(), state)
        failed = found["errors"]
    if failed:
        raise EvalError("; ".join(failed))
    scores = {"notes": item["notes"], **retrieval_scores(item, found)}
    if with_llm:
        scores |= await grade_answer(state)
    return scores


async def evaluate(items: list[dict[str, Any]], with_llm: bool) -> list[dict[str, Any]]:
    """Evaluate all items with one MCP server."""
    await init_mcp_client()
    try:
        results = []
        for number, item in enumerate(items, start=1):
            print(f"item {number}/{len(items)}", file=sys.stderr, flush=True)
            results.append(await evaluate_item(item, with_llm))
        return results
    finally:
        await close_mcp_client()


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Return the averages over all items."""
    summary: dict[str, Any] = {"items": len(results)}
    for kind in ("precedents", "news"):
        for metric, name in (
            ("hit", "hit@k"),
            ("precision", "precision"),
            ("random_precision", "random_precision"),
            ("returned", "returned"),
        ):
            summary[f"{name}_{kind}"] = fmean(result[kind][metric] for result in results)
    threshold = get_settings().rag_faithfulness_threshold
    for metric, minimum in (
        ("faithfulness", threshold),
        ("answer_relevancy", RELEVANCY_THRESHOLD),
    ):
        if metric in results[0]:
            scores = [result[metric] for result in results]
            summary[metric] = fmean(scores)
            summary[f"{metric}_passed"] = sum(score >= minimum for score in scores)
    return summary


def print_table(results: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    with_llm = "faithfulness" in summary
    header = f"{'#':>2}  {'precedents':<16} {'news':<16}"
    print(header + ("faithful  relevant  " if with_llm else "") + "item")
    for number, result in enumerate(results, start=1):
        cells = [
            f"{'hit ' if result[kind]['hit'] else 'miss'} "
            f"{result[kind]['precision']:>4.0%} of {result[kind]['returned']}"
            for kind in ("precedents", "news")
        ]
        row = f"{number:>2}  {cells[0]:<16} {cells[1]:<16}"
        if with_llm:
            row += f"{result['faithfulness']:<9.2f} {result['answer_relevancy']:<9.2f} "
        print(row + result["notes"])

    print()
    for kind in ("precedents", "news"):
        print(
            f"{kind:<11} hit@k {summary[f'hit@k_{kind}']:.2f}   "
            f"precision {summary[f'precision_{kind}']:.2f} "
            f"(random: {summary[f'random_precision_{kind}']:.2f})   "
            f"returned {summary[f'returned_{kind}']:.1f} on average"
        )
    if with_llm:
        for metric in ("faithfulness", "answer_relevancy"):
            print(
                f"{metric:<17} mean {summary[metric]:.2f}, "
                f"{summary[f'{metric}_passed']}/{summary['items']} passed"
            )


def failures(summary: dict[str, Any]) -> list[str]:
    """Return why the eval failed, or nothing if it passed."""
    reasons = []
    if summary["hit@k_precedents"] == 0:
        reason = "no item has a correct precedent"
        if summary["returned_precedents"] == 0 and get_settings().embedding_fast:
            reason += (
                ". Fast embeddings cannot find similar texts: "
                "run `uv run python -m scripts.seed --reset` in backend/, which deletes all data, "
                "and set EMBEDDING_FAST=false"
            )
        reasons.append(reason)
    threshold = get_settings().rag_faithfulness_threshold
    if summary.get("faithfulness", threshold) < threshold:
        reasons.append(f"mean faithfulness is below {threshold}")
    return reasons


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate retrieval and the line analyst.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--max-items", type=int, default=10)
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    parser.add_argument("--with-llm", action="store_true", help="also grade the answers; uses Groq")
    args = parser.parse_args(argv)
    if args.max_items < 1:
        parser.error("--max-items must be at least 1")
    if args.with_llm and get_settings().groq_api_key.get_secret_value() in ("", "replace_me"):
        print("ERROR --with-llm needs GROQ_API_KEY in backend/.env", file=sys.stderr)
        return 1

    for stream in (sys.stdout, sys.stderr):
        # Windows consoles often default to an encoding that lacks some characters.
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    try:
        results = asyncio.run(evaluate(load_dataset(args.dataset, args.max_items), args.with_llm))
    except FileNotFoundError:
        print(f"ERROR {args.dataset} not found. Run make build-rag-dataset.", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"ERROR {type(error).__name__}: {error}", file=sys.stderr)
        return 1

    summary = summarize(results)
    if args.json:
        print(json.dumps({"summary": summary, "items": results}, indent=2, ensure_ascii=False))
    else:
        print_table(results, summary)
    reasons = failures(summary)
    for reason in reasons:
        print(f"FAILED {reason}", file=sys.stderr)
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())
