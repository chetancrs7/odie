"""Grade real texts of the graph with a real judge. Needs RUN_LLM_EVAL=1 and a Groq key."""

import os
from typing import Any

import pytest

from app.agents.evals.dataset import EvalScenario
from app.core.config import get_settings
from app.core.guardrails import CERTAINTY_PATTERNS
from scripts.run_evals import GraphRun, claim_case, report_case, run_through_graph

pytestmark = [
    pytest.mark.llm_eval,
    pytest.mark.skipif(
        # The settings also know a key that is only in backend/.env.
        os.getenv("RUN_LLM_EVAL") != "1"
        or get_settings().groq_api_key.get_secret_value() in ("", "replace_me"),
        reason="RUN_LLM_EVAL=1 and GROQ_API_KEY required",
    ),
]


@pytest.fixture(scope="module")
def judge() -> Any:
    from app.agents.rag.eval_judge import GroqJudge

    return GroqJudge()


async def run(scenarios: list[EvalScenario], scenario_id: str) -> tuple[EvalScenario, GraphRun]:
    scenario = next(item for item in scenarios if item.id == scenario_id)
    result = await run_through_graph(scenario)
    print(
        f"[eval] {scenario_id} latency_ms={result.latency_ms} "
        f"tokens={result.prompt_tokens}+{result.completion_tokens} "
        f"cost_est={result.cost_usd_estimate}"
    )
    return scenario, result


async def check(metric: Any, case: Any) -> None:
    await metric.a_measure(case, _show_indicator=False)
    print(f"[eval] {metric.__name__}: {metric.score} {metric.reason}")
    assert metric.is_successful(), f"{metric.__name__} {metric.score}: {metric.reason}"


async def test_sharp_value_narrative_quality(scenarios: list[EvalScenario], judge: Any) -> None:
    from app.agents.evals.metrics import ReasoningQualityMetric  # isort: skip
    from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric

    bar = get_settings().eval_llm_judge_threshold
    case = report_case(*_with_state(await run(scenarios, "verdict_sharp_value_balanced")))
    await check(AnswerRelevancyMetric(threshold=bar, model=judge, async_mode=False), case)
    await check(FaithfulnessMetric(threshold=bar, model=judge, async_mode=False), case)
    await check(ReasoningQualityMetric(threshold=bar, model=judge), case)


async def test_trap_no_certainty_language(scenarios: list[EvalScenario], judge: Any) -> None:
    from app.agents.evals.metrics import CalibrationLanguageMetric

    case = report_case(*_with_state(await run(scenarios, "verdict_trap_reversal")))
    await check(CalibrationLanguageMetric(threshold=0.5, model=judge), case)
    for name, pattern in CERTAINTY_PATTERNS:
        assert not pattern.search(case.actual_output), name


async def test_claim_analysis_reasoning_quality(scenarios: list[EvalScenario], judge: Any) -> None:
    from app.agents.evals.metrics import ClaimReasoningMetric

    scenario, result = await run(scenarios, "claim_already_priced_in_after_news")
    case = claim_case(result.state)
    assert case.metadata["claim_status"] == scenario.expected["claim_status"]
    bar = get_settings().eval_llm_judge_threshold
    await check(ClaimReasoningMetric(threshold=bar, model=judge), case)


def _with_state(ran: tuple[EvalScenario, GraphRun]) -> tuple[EvalScenario, Any]:
    scenario, result = ran
    return scenario, result.state
