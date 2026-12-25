"""Compare the current results with the committed baseline."""

from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from app.agents.evals.dataset import EvalScenario
from app.agents.evals.deterministic import ScenarioResult, run_all, summarize
from app.core.config import get_settings
from scripts.run_evals import find_regressions, load_baseline, write_baseline

BASELINE_PATH = Path(__file__).resolve().parents[2] / "evals" / "baseline_scores.json"


@pytest.fixture
def baseline() -> dict[str, Any]:
    if not BASELINE_PATH.exists():
        pytest.skip("baseline_scores.json missing — run make evals-write-baseline and commit")
    return load_baseline(BASELINE_PATH)


def test_pass_rate_meets_baseline(scenarios: list[EvalScenario], baseline: dict[str, Any]) -> None:
    results = run_all(scenarios)
    problems = find_regressions(results, summarize(results), baseline)
    assert not problems, "\n".join(problems)


def test_baseline_file_valid(baseline: dict[str, Any]) -> None:
    assert datetime.fromisoformat(baseline["created_at_iso"]).tzinfo
    flags = baseline["scenarios"]
    assert all(isinstance(passed, bool) for passed in flags.values())
    assert baseline["deterministic_total"] == len(flags) > 0
    assert baseline["deterministic_passed"] == sum(flags.values())
    rate = baseline["deterministic_passed"] / baseline["deterministic_total"]
    assert baseline["deterministic_pass_rate"] == pytest.approx(rate, abs=0.0001)


def make_results(passed: int, failed: int) -> list[ScenarioResult]:
    return [
        ScenarioResult(f"s{number}", number < passed, "verdict", "ok", {})
        for number in range(passed + failed)
    ]


def compare(before: list[ScenarioResult], now: list[ScenarioResult], path: Path) -> list[str]:
    write_baseline(path, before, summarize(before))
    return find_regressions(now, summarize(now), load_baseline(path))


@pytest.fixture
def path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "eval_regression_max_drop", 0.05)
    return tmp_path / "baseline.json"


def test_unchanged_and_better_results_are_fine(path: Path) -> None:
    assert compare(make_results(19, 1), make_results(19, 1), path) == []
    assert compare(make_results(19, 1), make_results(20, 0), path) == []


def test_scenario_that_passed_before_must_pass(path: Path) -> None:
    # The pass rate falls by exactly 5 points, which alone would be allowed.
    problems = compare(make_results(20, 0), make_results(19, 1), path)
    assert problems == ["s19 passed in the baseline: ok"]


def test_new_failures_count_toward_the_pass_rate(path: Path) -> None:
    before = make_results(19, 0)
    assert compare(before, make_results(19, 1), path) == []
    assert compare(before, make_results(19, 2), path) == [
        "pass rate 90.5% is below the limit of 95.0%"
    ]
