"""Run the evals of the whole pipeline and print a report.

Usage: python -m scripts.run_evals [--dataset evals/full_eval_dataset.json] [--json]
           [--with-llm] [--write-baseline] [--baseline-path evals/baseline_scores.json]
           [--fail-on-regression]

By default only the rules that need no LLM are checked, without a database or network.

--with-llm also sends 4 scenarios through the real graph with Groq, and a judge model grades
the texts. The odds, the news, the probabilities and the user's profile come from the scenario
instead of the MCP server, the quant model and the database. Lines about this start with [llm].

A failed scenario or a low score is reported, but the exit code stays 0. It is 1 if the dataset
cannot be read, if an LLM run breaks, or with --fail-on-regression after a regression.
"""

import argparse
import asyncio
import io
import json
import sys
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

from langchain_core.callbacks import get_usage_metadata_callback

from app.agents.evals.dataset import (
    EvalScenario,
    default_baseline_path,
    default_dataset_path,
    load_dataset,
)
from app.agents.evals.deterministic import ScenarioResult, run_all, summarize
from app.agents.graph import get_graph
from app.agents.nodes import load_user_context, quant
from app.agents.nodes._base import describe_error, to_json
from app.agents.odds import implied_probability
from app.agents.state import MatchInfo, OddsTickRef, OdyxState, new_state
from app.core.config import get_settings
from app.mcp_server.client import _reset_for_testing, set_mcp_client_for_testing
from app.services.quant_model import QuantInput, QuantResult
from scripts.eval_rag import judge_context

# --- Baseline ---


def write_baseline(path: Path, results: list[ScenarioResult], summary: dict[str, Any]) -> None:
    baseline = {
        "created_at_iso": datetime.now(UTC).isoformat(timespec="seconds"),
        "deterministic_total": summary["total"],
        "deterministic_passed": summary["passed"],
        "deterministic_pass_rate": summary["pass_rate"],
        "scenarios": {result.scenario_id: result.passed for result in results},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8", newline="\n")


def load_baseline(path: Path) -> dict[str, Any]:
    baseline: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return baseline


def find_regressions(
    results: list[ScenarioResult], summary: dict[str, Any], baseline: dict[str, Any]
) -> list[str]:
    """Return what got worse than the baseline, or nothing.

    A scenario that passed before must still pass, however small the drop in the pass rate is.
    New and removed scenarios only count toward the pass rate.
    """
    before = baseline["scenarios"]
    problems = [
        f"{result.scenario_id} passed in the baseline: {result.detail}"
        for result in results
        if not result.passed and before.get(result.scenario_id)
    ]
    limit = baseline["deterministic_pass_rate"] - get_settings().eval_regression_max_drop
    # Rounded, because 1.0 - 0.05 is not exactly 0.95 in floating point.
    if summary["pass_rate"] < round(limit, 4):
        problems.append(f"pass rate {summary['pass_rate']:.1%} is below the limit of {limit:.1%}")
    return problems


# --- LLM runs ---

# Groq's prices in USD per million input and output tokens, from
# https://console.groq.com/docs/models on 2026-12-26.
PRICES = {
    "openai/gpt-oss-120b": (0.33, 0.71),
    "openai/gpt-oss-20b": (0.17, 0.36),
}
# For other models: a higher rate (Llama 3.3 70B), so that the estimate is rather too high.
DEFAULT_PRICE = (0.59, 0.79)

LLM_SCENARIO_IDS = (
    "verdict_sharp_value_balanced",
    "verdict_trap_reversal",
    "claim_already_priced_in_after_news",
    "bet_slip_single_value_over_exposure",
)

MATCH_ID = "00000000-0000-0000-0000-000000000001"
MATCH = MatchInfo(
    id=MATCH_ID,
    external_id="eval:1",
    league="EPL",
    home_team="Arsenal",
    away_team="Chelsea",
    kickoff_iso="2026-01-10T20:00:00+00:00",
    status="scheduled",
)

# Home win prices at 08:00, 09:00 and 10:00 that show the movement a scenario describes. The
# highest last price is the scenario's `best_odds`.
SHARP_PRICES = {"Pinnacle": (2.05, 1.92, 1.84), "bet365": (2.08, 2.04, 1.90)}
PRICES_BY_SCENARIO = {
    "verdict_sharp_value_balanced": SHARP_PRICES,
    # The recreational bookmaker drops and comes back, while the sharp one does not follow.
    "verdict_trap_reversal": {"Pinnacle": (1.88, 1.89, 1.89), "bet365": (2.02, 1.78, 1.90)},
    "bet_slip_single_value_over_exposure": {
        "Pinnacle": (2.15, 2.01, 1.92),
        "bet365": (2.18, 2.14, 1.98),
    },
}
# Neither item explains a movement.
NEUTRAL_NEWS = [
    ("Arsenal and Chelsea meet on Saturday evening", "Kickoff is at 20:00."),
    ("Referee appointed for Arsenal vs Chelsea", "The league has named the officials."),
]


class EvalError(Exception):
    """Raised when a scenario could not be run through the LLMs."""


def _tick(market: str, bookmaker: str, price: float, hour: int, is_opening: bool) -> OddsTickRef:
    return OddsTickRef(
        market=market,
        bookmaker=bookmaker,
        price=f"{price:.3f}",
        timestamp_iso=f"2026-01-10T{hour:02}:00:00+00:00",
        is_opening=is_opening,
        is_closing=False,
    )


class _ScenarioMCPClient:
    """Answers like OdyxMCPClient, with the data of one scenario."""

    def __init__(self, scenario: EvalScenario) -> None:
        given = scenario.input
        self.odds_history: list[OddsTickRef] = given.get("odds_history") or [
            _tick("1x2_home", bookmaker, price, 8 + index, index == 0)
            for bookmaker, prices in PRICES_BY_SCENARIO[scenario.id].items()
            for index, price in enumerate(prices)
        ]
        self.market_ticks = [
            *self.odds_history,
            _tick("1x2_draw", "Pinnacle", 3.60, 8, True),
            _tick("1x2_away", "Pinnacle", 4.20, 8, True),
        ]
        self.news: list[dict[str, Any]] = given.get("news_items") or [
            {
                "id": number,
                "source": "BBC Sport",
                "title": title,
                "body": body,
                "url": None,
                "published_at_iso": "2026-01-09T12:00:00+00:00",
            }
            for number, (title, body) in enumerate(NEUTRAL_NEWS, start=1)
        ]

    async def get_match_info(self, match_id: str) -> MatchInfo:
        return MATCH

    async def get_odds_history(
        self, match_id: str, market: str, limit: int = 50
    ) -> list[OddsTickRef]:
        return self.odds_history

    async def get_market_context_ticks(
        self, match_id: str, market_group: str, limit: int = 50
    ) -> list[OddsTickRef]:
        return self.market_ticks

    async def get_team_news(self, match_id: str, limit: int = 10) -> list[dict[str, Any]]:
        return self.news

    async def get_team_form(self, team_name: str, league_code: int) -> dict[str, Any]:
        return {"found": False, "team_name": team_name, "league_code": league_code}

    async def search_precedents(self, **arguments: Any) -> list[dict[str, Any]]:
        return []

    async def search_news(self, **arguments: Any) -> list[dict[str, Any]]:
        # The claim check searches this match's news. The other search wants other matches.
        return self.news if arguments.get("match_id") else []

    async def list_tools(self) -> list[dict[str, str]]:
        return []


@dataclass(frozen=True)
class _FixedModel:
    """Stands in for the quant model, with the scenario's probability for the home win."""

    home_prob: float

    def predict(self, q: QuantInput) -> QuantResult:
        rest = 1 - self.home_prob
        probabilities = {"home": self.home_prob, "draw": rest * 0.54, "away": rest * 0.46}
        favorite = max(probabilities, key=lambda side: probabilities[side])
        return QuantResult(
            home_prob=probabilities["home"],
            draw_prob=probabilities["draw"],
            away_prob=probabilities["away"],
            confidence=probabilities[favorite],
            favorite=favorite,
            is_fallback=False,
            model_version="eval",
            features_used={},
        )


def _profile(scenario: EvalScenario) -> dict[str, Any]:
    given = scenario.input
    return {
        "risk_appetite": given.get("appetite", "balanced"),
        "bankroll_band": given.get("bankroll_band"),
        "max_exposure_pct": given.get("max_exposure_pct", 0.02),
    }


@contextmanager
def scenario_data(scenario: EvalScenario) -> Iterator[None]:
    """Let the graph read this scenario instead of the MCP server, model and database."""
    client = _ScenarioMCPClient(scenario)
    prob = scenario.input.get("prob")
    if prob is None:
        prob = implied_probability(client.market_ticks, "1x2_home")
    set_mcp_client_for_testing(client)
    try:
        with (
            patch.object(quant, "_get_model", lambda: _FixedModel(prob)),
            patch.object(load_user_context, "_fetch_profile", lambda user_id: _profile(scenario)),
        ):
            yield
    finally:
        _reset_for_testing()


def build_state(scenario: EvalScenario) -> OdyxState:
    given = scenario.input
    bet = None
    if scenario.category == "bet_slip":
        bet = {name: given[name] for name in ("selection", "user_odds", "stake", "bet_type")}
        bet["legs"] = given["legs"]
    return new_state(
        MATCH_ID, "1x2_home", user_id="eval", user_claim=given.get("claim_text"), bet_context=bet
    )


def estimate_cost(usage: dict[str, Any]) -> float:
    """Return the cost in USD of the tokens used per model."""
    cost = 0.0
    for model, tokens in usage.items():
        input_price, output_price = PRICES.get(model, DEFAULT_PRICE)
        cost += tokens["input_tokens"] * input_price + tokens["output_tokens"] * output_price
    return cost / 1_000_000


@dataclass(frozen=True)
class GraphRun:
    state: OdyxState
    # Of the graph only, without the judge
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    # None if the model did not report its tokens
    cost_usd_estimate: float | None

    def costs(self) -> dict[str, Any]:
        return {
            "latency_ms": self.latency_ms,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cost_usd_estimate": self.cost_usd_estimate,
        }


async def run_through_graph(scenario: EvalScenario) -> GraphRun:
    """Run the real graph with real LLMs on the data of a scenario."""
    with scenario_data(scenario), get_usage_metadata_callback() as callback:
        started = time.perf_counter()
        state: OdyxState = await get_graph().ainvoke(build_state(scenario))
        latency_ms = round((time.perf_counter() - started) * 1000)
    # The nodes replace a failed LLM call with fixed text, which would be graded otherwise.
    # Removed citations and filtered phrases are the LLM's mistakes, not failures of the run.
    failed = [
        error
        for error in state["errors"]
        if "invalid citations" not in error and "output guardrail flags" not in error
    ]
    if failed:
        raise EvalError("; ".join(failed))
    usage = callback.usage_metadata
    return GraphRun(
        state=state,
        latency_ms=latency_ms,
        prompt_tokens=sum(tokens["input_tokens"] for tokens in usage.values()),
        completion_tokens=sum(tokens["output_tokens"] for tokens in usage.values()),
        cost_usd_estimate=round(estimate_cost(dict(usage)), 6) if usage else None,
    )


def expected_verdict(scenario: EvalScenario, state: OdyxState) -> str:
    """Return the dataset's verdict, or the graph's for scenarios that are not about one."""
    verdict: str = scenario.expected.get("recommendation") or state["final_report"]["verdict"]  # type: ignore[index]
    return verdict


def report_case(scenario: EvalScenario, state: OdyxState) -> Any:
    """Return the DeepEval test case for the narrative of the report."""
    # First, because it turns DeepEval's telemetry off.
    import app.agents.rag.eval_judge  # noqa: F401  # isort: skip
    from deepeval.test_case import LLMTestCase

    context = judge_context(state)
    for field in ("movement_analysis", "risk_assessment", "portfolio_assessment", "claim_analysis"):
        if state.get(field):
            context.append(f"{field}: {to_json(state.get(field))}")
    report = state["final_report"] or {}
    return LLMTestCase(
        # Without the match and the odds in the question, the judge finds them irrelevant.
        input=(
            "Explain to a bettor why the odds moved and what follows for the bet. "
            + judge_context(state)[0]
            + (f" The bettor heard: {state['user_claim']}." if state.get("user_claim") else "")
        ),
        actual_output=report["narrative"],
        retrieval_context=context,
        metadata={"expected_verdict": expected_verdict(scenario, state)},
    )


def claim_case(state: OdyxState) -> Any:
    """Return the DeepEval test case for the explanation of the claim check."""
    import app.agents.rag.eval_judge  # noqa: F401  # isort: skip
    from deepeval.test_case import LLMTestCase

    claim = state["claim_analysis"] or {}
    timeline = ("published_at_iso", "line_moved_at_iso", "gap_minutes", "move_pct")
    return LLMTestCase(
        input=claim["claim_text"],
        actual_output=claim["reasoning"],
        metadata={
            "claim_status": claim["status"],
            "timeline": {name: claim[name] for name in timeline},
        },
    )


async def grade(scenario: EvalScenario, state: OdyxState, judge: Any) -> dict[str, Any]:
    """Return the score, the result and the reason of each metric."""
    # First, because it turns DeepEval's telemetry off.
    from app.agents.evals import metrics  # isort: skip
    from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric

    bar = get_settings().eval_llm_judge_threshold
    case = report_case(scenario, state)
    checks: list[tuple[str, Any, Any]] = [
        (
            "answer_relevancy",
            AnswerRelevancyMetric(threshold=bar, model=judge, async_mode=False),
            case,
        ),
        ("faithfulness", FaithfulnessMetric(threshold=bar, model=judge, async_mode=False), case),
        ("reasoning_quality", metrics.ReasoningQualityMetric(threshold=bar, model=judge), case),
        ("calibration_language", metrics.CalibrationLanguageMetric(model=judge), case),
    ]
    if state.get("claim_analysis"):
        checks.append(
            (
                "claim_reasoning",
                metrics.ClaimReasoningMetric(threshold=bar, model=judge),
                claim_case(state),
            )
        )
    scores = {}
    # One at a time, because of the rate limit.
    for name, metric, test_case in checks:
        await metric.a_measure(test_case, _show_indicator=False)
        scores[name] = {
            "score": round(metric.score, 2),
            "passed": bool(metric.is_successful()),
            "reason": metric.reason,
        }
    return scores


async def run_llm_evals(scenarios: list[EvalScenario]) -> list[dict[str, Any]]:
    """Run and grade the selected scenarios. One that breaks does not stop the others."""
    from app.agents.rag.eval_judge import GroqJudge

    by_id = {scenario.id: scenario for scenario in scenarios if not scenario.skip}
    judge = GroqJudge()
    results: list[dict[str, Any]] = []
    for name in LLM_SCENARIO_IDS:
        print(f"[llm] running {name}", file=sys.stderr, flush=True)
        if name not in by_id:
            results.append({"id": name, "error": "not in the dataset"})
            continue
        scenario = by_id[name]
        try:
            run = await run_through_graph(scenario)
            results.append(
                {
                    "id": name,
                    "error": None,
                    # None if the scenario is not about a verdict
                    "expected_verdict": scenario.expected.get("recommendation"),
                    "verdict": (run.state["final_report"] or {})["verdict"],
                    "metrics": await grade(scenario, run.state, judge),
                    **run.costs(),
                }
            )
        except Exception as error:
            results.append({"id": name, "error": describe_error(error)})
    return results


def summarize_llm(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Return the totals over the runs that did not break."""
    done = [result for result in results if not result["error"]]
    costs = [result["cost_usd_estimate"] for result in done]
    graded = [metric for result in done for metric in result["metrics"].values()]
    return {
        "scenarios": len(results),
        "broken": len(results) - len(done),
        "metrics": len(graded),
        "metrics_passed": sum(metric["passed"] for metric in graded),
        "verdicts_unexpected": sum(
            result["expected_verdict"] not in (None, result["verdict"]) for result in done
        ),
        "latency_ms_mean": round(sum(r["latency_ms"] for r in done) / len(done)) if done else None,
        "prompt_tokens": sum(result["prompt_tokens"] for result in done),
        "completion_tokens": sum(result["completion_tokens"] for result in done),
        "cost_usd_estimate": None if None in costs else round(sum(costs), 6),
    }


# --- Report ---


def _usd(cost: float | None) -> str:
    return "n/a" if cost is None else f"${cost:.6f}"


def print_table(
    scenarios: list[EvalScenario],
    results: list[ScenarioResult],
    summary: dict[str, Any],
    duration_ms: int,
) -> None:
    by_id = {result.scenario_id: result for result in results}
    print(f"{'ID':<41} {'CATEGORY':<12} {'RESULT':<7} DETAIL")
    for scenario in scenarios:
        result = by_id.get(scenario.id)
        if result is None:
            status, detail = "SKIP", scenario.description
        else:
            status, detail = "PASS" if result.passed else "FAIL", result.detail
        print(f"{scenario.id:<41} {scenario.category:<12} {status:<7} {detail}")
    print("─────")
    print(
        f"Total: {summary['total']}  Passed: {summary['passed']}  Failed: {summary['failed']}  "
        f"Skipped: {summary['skipped']}  Pass rate: {summary['pass_rate']:.1%}  "
        f"Duration: {duration_ms}ms"
    )


def print_llm(results: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    for result in results:
        print(f"[llm] {result['id']}")
        if result["error"]:
            print(f"[llm]   ERROR {result['error']}")
            continue
        expected = result["expected_verdict"]
        print(
            f"[llm]   verdict {result['verdict']}" + (f", expected {expected}" if expected else "")
        )
        for name, metric in result["metrics"].items():
            status = "PASS" if metric["passed"] else "FAIL"
            print(f"[llm]   {name:<21} {metric['score']:.2f} {status}  {metric['reason']}")
        print(
            f"[llm]   latency_ms={result['latency_ms']} prompt_tokens={result['prompt_tokens']} "
            f"completion_tokens={result['completion_tokens']} "
            f"cost_usd_estimate={_usd(result['cost_usd_estimate'])}"
        )
    print(
        f"[llm] Scenarios: {summary['scenarios']}  Broken: {summary['broken']}  "
        f"Unexpected verdicts: {summary['verdicts_unexpected']}  "
        f"Metrics passed: {summary['metrics_passed']}/{summary['metrics']}  "
        f"Tokens: {summary['prompt_tokens']} + {summary['completion_tokens']}  "
        f"Estimated cost without the judge: {_usd(summary['cost_usd_estimate'])}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the evals of the whole pipeline.")
    parser.add_argument("--dataset", type=Path, default=default_dataset_path())
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    parser.add_argument("--with-llm", action="store_true", help="also grade real texts; uses Groq")
    parser.add_argument("--write-baseline", action="store_true", help="save the results")
    parser.add_argument("--baseline-path", type=Path, default=default_baseline_path())
    parser.add_argument(
        "--fail-on-regression", action="store_true", help="exit 1 if worse than the baseline"
    )
    args = parser.parse_args(argv)
    if args.with_llm and get_settings().groq_api_key.get_secret_value() in ("", "replace_me"):
        print("ERROR --with-llm needs GROQ_API_KEY in backend/.env", file=sys.stderr)
        return 1

    for stream in (sys.stdout, sys.stderr):
        # Windows consoles often default to an encoding that lacks some characters.
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")

    try:
        scenarios = load_dataset(args.dataset)
    except FileNotFoundError:
        print(f"ERROR {args.dataset} not found. Run make build-eval-dataset.", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"ERROR {error}", file=sys.stderr)
        return 1

    started = time.perf_counter()
    results = run_all(scenarios)
    duration_ms = round((time.perf_counter() - started) * 1000)
    summary = summarize(results, skipped=len(scenarios) - len(results))
    output: dict[str, Any] = {
        "scenarios": [asdict(result) for result in results],
        "summary": summary,
        "duration_ms": duration_ms,
    }
    if not args.json:
        print_table(scenarios, results, summary, duration_ms)

    # Before the baseline is replaced, or a regression could never be found.
    exit_code = 0
    if args.fail_on_regression:
        if args.baseline_path.exists():
            problems = find_regressions(results, summary, load_baseline(args.baseline_path))
            for problem in problems:
                print(f"REGRESSION {problem}", file=sys.stderr)
            exit_code = 1 if problems else 0
        else:
            print(f"No baseline at {args.baseline_path}, nothing to compare.", file=sys.stderr)
    if args.write_baseline:
        write_baseline(args.baseline_path, results, summary)
        print(f"Wrote the baseline to {args.baseline_path}", file=sys.stderr)

    if args.with_llm:
        llm_results = asyncio.run(run_llm_evals(scenarios))
        llm_summary = summarize_llm(llm_results)
        output["llm"] = {"scenarios": llm_results, "summary": llm_summary}
        if not args.json:
            print_llm(llm_results, llm_summary)
        if llm_summary["broken"]:
            exit_code = 1
    if args.json:
        print(json.dumps(output, indent=2, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
