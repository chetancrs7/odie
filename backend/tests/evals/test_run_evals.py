"""Test the report, and the LLM pass with fake LLMs."""

import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from pydantic import BaseModel, SecretStr

from app.agents import llm
from app.agents.evals.dataset import EvalScenario
from app.agents.rag.eval_judge import GroqJudge
from app.agents.schemas import FinalReport, MovementVerdict
from app.core.config import get_settings
from app.mcp_server import client as mcp_client
from scripts import run_evals
from tests.agents.fake_llm import CANNED, FakeRawLLM, FakeStructuredLLM

SHARP, TRAP, CLAIM, BET = run_evals.LLM_SCENARIO_IDS


def pick(scenarios: list[EvalScenario], scenario_id: str) -> EvalScenario:
    return next(scenario for scenario in scenarios if scenario.id == scenario_id)


def use_llm(monkeypatch: pytest.MonkeyPatch, model: Any) -> None:
    monkeypatch.setattr(llm, "get_deep_llm", lambda: model)


def movement(kind: str) -> dict[type[BaseModel], BaseModel]:
    return {MovementVerdict: CANNED[MovementVerdict].model_copy(update={"type": kind})}


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "baseline.json"


def test_json_is_the_only_output(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_evals.main(["--json"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output.keys() == {"scenarios", "summary", "duration_ms"}
    assert output["summary"]["pass_rate"] == 1.0
    assert len(output["scenarios"]) == output["summary"]["total"]


def test_baseline_and_regression(path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    arguments = ["--baseline-path", str(path), "--fail-on-regression"]
    assert run_evals.main(arguments) == 0
    assert "nothing to compare" in capsys.readouterr().err
    assert run_evals.main([*arguments, "--write-baseline"]) == 0
    assert run_evals.main(arguments) == 0

    dataset = path.with_name("dataset.json")
    scenarios = json.loads(run_evals.default_dataset_path().read_text(encoding="utf-8"))
    scenarios[0]["expected"]["recommendation"] = "WAIT"
    scenarios[1]["skip"] = True
    dataset.write_text(json.dumps(scenarios), encoding="utf-8")
    capsys.readouterr()
    # Replacing the baseline in the same run must not hide the regression.
    changed = [*arguments, "--dataset", str(dataset), "--write-baseline"]
    assert run_evals.main(changed) == 1
    printed = capsys.readouterr()
    assert f"REGRESSION {SHARP} passed in the baseline" in printed.err
    assert "FAIL    recommendation: expected WAIT, got VALUE" in printed.out
    assert "SKIP" in printed.out


def test_missing_dataset(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_evals.main(["--dataset", str(tmp_path / "none.json")]) == 1
    assert "make build-eval-dataset" in capsys.readouterr().err


def test_with_llm_needs_a_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr("replace_me"))
    assert run_evals.main(["--with-llm"]) == 1
    assert "needs GROQ_API_KEY" in capsys.readouterr().err


def test_cost() -> None:
    million = {"input_tokens": 1_000_000, "output_tokens": 1_000_000}
    assert run_evals.estimate_cost({"openai/gpt-oss-120b": million}) == pytest.approx(1.04)
    assert run_evals.estimate_cost({"other": million}) == pytest.approx(1.38)


@pytest.mark.parametrize("scenario_id", run_evals.PRICES_BY_SCENARIO)
def test_prices_end_at_the_best_odds(scenario_id: str, scenarios: list[EvalScenario]) -> None:
    last = [prices[-1] for prices in run_evals.PRICES_BY_SCENARIO[scenario_id].values()]
    assert max(last) == pick(scenarios, scenario_id).input["best_odds"]


@pytest.mark.parametrize(
    ("scenario_id", "kind", "verdict"),
    [(SHARP, "sharp", "VALUE"), (TRAP, "trap", "TRAP_PASS")],
)
async def test_graph_reaches_the_expected_verdict(
    scenario_id: str,
    kind: str,
    verdict: str,
    scenarios: list[EvalScenario],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If the LLM classifies the movement as intended, the graph agrees with the dataset."""
    use_llm(monkeypatch, FakeStructuredLLM(movement(kind)))
    scenario = pick(scenarios, scenario_id)
    state = (await run_evals.run_through_graph(scenario)).state
    assert state["final_report"] is not None
    assert state["final_report"]["verdict"] == verdict == scenario.expected["recommendation"]
    assert state["final_report"]["ev_pct"] == scenario.expected["ev_pct"]
    assert mcp_client._FAKE_CLIENT is None


async def test_graph_agrees_about_claim_and_bet(
    scenarios: list[EvalScenario], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_llm(monkeypatch, FakeStructuredLLM())
    scenario = pick(scenarios, CLAIM)
    claim = (await run_evals.run_through_graph(scenario)).state["claim_analysis"]
    assert claim is not None
    assert claim["status"] == scenario.expected["claim_status"]
    assert claim["gap_minutes"] == scenario.expected["gap_minutes"]

    scenario = pick(scenarios, BET)
    portfolio = (await run_evals.run_through_graph(scenario)).state["portfolio_assessment"]
    assert portfolio is not None
    for name, expected in scenario.expected.items():
        assert portfolio[name] == expected, name


async def test_replaced_llm_answers_are_not_graded(
    scenarios: list[EvalScenario], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_llm(monkeypatch, FakeRawLLM(TimeoutError("too slow")))
    with pytest.raises(run_evals.EvalError, match="too slow"):
        await run_evals.run_through_graph(pick(scenarios, SHARP))
    assert mcp_client._FAKE_CLIENT is None


async def test_grading_covers_every_metric(
    scenarios: list[EvalScenario], monkeypatch: pytest.MonkeyPatch
) -> None:
    risky = CANNED[FinalReport].model_copy(update={"narrative": "A guaranteed win."})
    use_llm(monkeypatch, FakeStructuredLLM({FinalReport: risky}))
    judgement = json.dumps(
        {
            "truths": ["a"],
            "claims": ["a"],
            "statements": ["a"],
            "verdicts": [{"verdict": "yes", "reason": "r"}],
            "reason": "SCORE: 0.9\nREASON: fine",
        }
    )
    judge = GroqJudge(FakeListChatModel(responses=[judgement]))
    scenario = pick(scenarios, CLAIM)
    state = (await run_evals.run_through_graph(scenario)).state
    scores = await run_evals.grade(scenario, state, judge)
    assert {name: score["passed"] for name, score in scores.items()} == {
        "answer_relevancy": True,
        "faithfulness": True,
        "reasoning_quality": True,
        "calibration_language": False,
        "claim_reasoning": True,
    }
