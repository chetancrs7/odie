"""Run the committed scenarios, and check that the runner notices what is wrong."""

import json
from pathlib import Path
from typing import Any

import pytest

from app.agents.evals.dataset import CATEGORIES, EvalScenario, load_dataset, validate_dataset
from app.agents.evals.deterministic import run_all, run_scenario, summarize
from scripts import build_full_eval_dataset
from tests.evals.conftest import load_committed, non_skipped

LOADED = {scenario.id: scenario for scenario in non_skipped(load_committed())}


def changed(name: str, **expected: Any) -> EvalScenario:
    """Return a committed scenario with other expected values."""
    scenario = LOADED[name]
    return scenario.model_copy(update={"expected": {**scenario.expected, **expected}})


@pytest.mark.parametrize("scenario_id", LOADED)
def test_scenario_passes(scenario_id: str) -> None:
    result = run_scenario(LOADED[scenario_id])
    assert result.passed, f"{scenario_id}: {result.detail} | actual={result.actual}"


def test_dataset_validates(scenarios: list[EvalScenario]) -> None:
    validate_dataset(scenarios)
    assert len(non_skipped(scenarios)) >= 16


def test_all_scenarios_pass(scenarios: list[EvalScenario]) -> None:
    assert summarize(run_all(scenarios))["pass_rate"] >= 0.95


def test_category_coverage() -> None:
    assert {scenario.category for scenario in LOADED.values()} == CATEGORIES


def test_dataset_matches_the_script(scenarios: list[EvalScenario]) -> None:
    committed = [
        scenario.model_dump()
        for scenario in scenarios
        if not scenario.id.startswith("bet_slip_db_")  # from --include-db
    ]
    assert committed == build_full_eval_dataset.SCENARIOS, "run make build-eval-dataset"


@pytest.mark.parametrize(
    ("scenario", "detail"),
    [
        (
            changed("verdict_sharp_value_balanced", recommendation="WAIT"),
            "recommendation: expected WAIT, got VALUE",
        ),
        (
            changed("kelly_balanced_capped_by_exposure", kelly_fraction=0.026),
            "kelly_fraction: expected 0.026, got 0.025",
        ),
        (
            changed("bet_slip_single_negative_ev_no_kelly", kelly_fraction=0.0),
            "kelly_fraction: expected 0.0, got None",
        ),
        (
            changed("guardrail_blocks_injection", categories_include=["other"]),
            "categories_include: expected ['other']",
        ),
        (
            changed("routing_deep_mode_goes_to_quant", next_node="no_signal"),
            "next_node: expected no_signal, got quant",
        ),
    ],
    ids=lambda value: value.id if isinstance(value, EvalScenario) else "",
)
def test_wrong_values_fail(scenario: EvalScenario, detail: str) -> None:
    result = run_scenario(scenario)
    assert not result.passed
    assert detail in result.detail


def test_exception_is_a_failure() -> None:
    result = run_scenario(LOADED["kelly_no_edge_is_zero"].model_copy(update={"input": {}}))
    assert (result.passed, result.detail) == (False, "error: KeyError: 'prob'")


def test_summary_leaves_out_skipped_scenarios() -> None:
    good = LOADED["verdict_trap_reversal"]
    bad = changed("verdict_sharp_value_balanced", recommendation="WAIT")
    skipped = LOADED["kelly_no_edge_is_zero"].model_copy(update={"skip": True})
    summary = summarize(run_all([good, bad, skipped]), skipped=1)
    assert summary == {
        "total": 2,
        "passed": 1,
        "failed": 1,
        "skipped": 1,
        "pass_rate": 0.5,
        "by_category": {"verdict": {"total": 2, "passed": 1, "failed": 1}},
    }
    assert summarize([])["pass_rate"] == 0.0


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"id": "Not Snake"}, "not snake_case"),
        ({"category": "other"}, "unknown category"),
        ({"description": " "}, "empty description"),
        ({"expected": {}}, "empty expected"),
        ({"expected": {"appetite": "balanced"}}, "lacks ['recommendation']"),
        ({"expected": {"recommendation": "WAIT", "typo": 1}}, "unknown fields ['typo']"),
        ({"input": None}, "scenario 1"),
    ],
)
def test_invalid_scenarios_are_rejected(
    change: dict[str, Any], message: str, tmp_path: Path
) -> None:
    path = tmp_path / "dataset.json"
    scenario = {**LOADED["verdict_trap_reversal"].model_dump(), **change}
    path.write_text(json.dumps([scenario]), encoding="utf-8")
    with pytest.raises(ValueError) as error:
        load_dataset(path)
    assert message in str(error.value)


def test_duplicates_and_broken_files_are_rejected(tmp_path: Path) -> None:
    scenario = LOADED["verdict_trap_reversal"]
    with pytest.raises(ValueError, match="duplicate id"):
        validate_dataset([scenario, scenario])
    path = tmp_path / "dataset.json"
    path.write_text("[{", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        load_dataset(path)
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="list of scenarios"):
        load_dataset(path)
