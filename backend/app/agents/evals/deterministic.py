"""Run scenarios against the rules that decide without an LLM.

Every check calls the same functions as the graph and the API: no database, MCP server, LLM or
network. The thresholds come from the settings, so an environment variable that changes one
(for example RISK_BALANCED_MIN_EV_PCT) can change results. That is intended.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from app.agents.evals.dataset import EvalScenario
from app.agents.graph import (
    route_after_claim_analyst,
    route_after_data_hunter,
    route_after_line_analyst,
    route_after_portfolio_risk,
)
from app.agents.nodes import risk_manager
from app.agents.rag.query import movement_stats
from app.agents.state import OdyxState, new_state
from app.core.guardrails import check_user_claim
from app.services.bet_slip import (
    assess_portfolio,
    compute_kelly_raw,
    compute_kelly_scaled,
    compute_suggested_stake_pct,
    detect_correlations,
)
from app.services.claim_check import classify_claim, compute_timeline, filter_relevant_news

# Percentages have 2 decimals. Fractions of the bankroll are small (0.025), so they need a
# tighter limit to notice a change.
TOLERANCE = 0.01
FRACTION_TOLERANCE = 0.0001
FRACTIONS = {"kelly_fraction_raw", "kelly_fraction", "suggested_stake_pct"}

ROUTES: dict[str, Callable[[OdyxState], str]] = {
    "route_after_data_hunter": route_after_data_hunter,
    "route_after_line_analyst": route_after_line_analyst,
    "route_after_claim_analyst": route_after_claim_analyst,
    "route_after_portfolio_risk": route_after_portfolio_risk,
}

BET_FIELDS = (
    "selection",
    "user_odds",
    "best_odds",
    "prob",
    "stake",
    "bet_type",
    "legs",
    "appetite",
    "bankroll_band",
    "max_exposure_pct",
)


@dataclass(frozen=True)
class ScenarioResult:
    scenario_id: str
    passed: bool
    category: str
    # "ok", or what differs
    detail: str
    # The computed values
    actual: dict[str, Any]


def _appetite(name: str) -> risk_manager.Appetite:
    appetite = risk_manager.resolve_appetite({"risk_appetite": name})
    if appetite != name:
        raise ValueError(f"unknown appetite {name!r}")
    return appetite


def _risk(values: dict[str, Any], appetite: risk_manager.Appetite) -> tuple[str, float]:
    recommendation, _, ev_pct = risk_manager._compute_risk(
        prob=values["prob"],
        best_odds=values["best_odds"],
        user_odds=values.get("user_odds"),
        movement_type=values["movement_type"],
        movement_conf=values["movement_conf"],
        appetite=appetite,
    )
    return recommendation, ev_pct


def _verdict(scenario: EvalScenario) -> dict[str, Any]:
    appetite = _appetite(scenario.input.get("appetite", "balanced"))
    recommendation, ev_pct = _risk(scenario.input, appetite)
    return {"recommendation": recommendation, "appetite": appetite, "ev_pct": ev_pct}


def _by_appetite(scenario: EvalScenario) -> dict[str, Any]:
    return {
        "recommendation_by_appetite": {
            name: _risk(scenario.input, _appetite(name))[0]
            for name in scenario.expected["recommendation_by_appetite"]
        }
    }


def _bet_slip(scenario: EvalScenario) -> dict[str, Any]:
    return assess_portfolio(**{name: scenario.input[name] for name in BET_FIELDS})


def _claim(scenario: EvalScenario) -> dict[str, Any]:
    """Take the same steps as the claim_analyst node, without its search and LLM."""
    values, limits = scenario.input, scenario.input["thresholds"]
    news = filter_relevant_news(values["news_items"], limits["min_similarity"])
    timeline = compute_timeline(
        values["odds_history"],
        news[0] if news else None,
        move_threshold_pct=limits["move_threshold_pct"],
    )
    decision = classify_claim(
        has_relevant_news=bool(news),
        timeline=timeline,
        partial_move_threshold_pct=limits["partial_move_threshold_pct"],
        timeline_window_hours=limits["timeline_window_hours"],
        news_max_age_hours=limits["news_max_age_hours"],
        # Required: the current time would make the result change from day to day.
        now_iso=values["now_iso"],
    )
    return {"claim_status": decision["status"], **timeline}


def _guardrails(scenario: EvalScenario) -> dict[str, Any]:
    result = check_user_claim(scenario.input["text"])
    return {"allowed": result.allowed, "categories_include": result.categories}


def _routing(scenario: EvalScenario) -> dict[str, Any]:
    overrides = scenario.input["state_overrides"]
    if unknown := overrides.keys() - OdyxState.__annotations__.keys():
        raise ValueError(f"unknown state fields {sorted(unknown)}")
    state = cast(OdyxState, {**new_state("eval-match", "1x2_home"), **overrides})
    route_fn = scenario.expected["route_fn"]
    return {
        "route_fn": route_fn,
        "next_node": ROUTES[route_fn](state),
        "movement_pct": movement_stats(state["odds_history"]).get("movement_pct"),
    }


def _correlation(scenario: EvalScenario) -> dict[str, Any]:
    flags, warnings = detect_correlations(scenario.input["selections"])
    relations = [flag["relation"] for flag in flags]
    return {
        "flag_count": len(flags),
        "has_mutually_exclusive": "mutually_exclusive" in relations,
        "relations": relations,
        "warnings": warnings,
    }


def _kelly(scenario: EvalScenario) -> dict[str, Any]:
    values = scenario.input
    raw = compute_kelly_raw(values["prob"], values["odds"])
    scaled = compute_kelly_scaled(raw, _appetite(values["appetite"]))
    return {
        "kelly_fraction_raw": round(raw, 4),
        "kelly_fraction": round(scaled, 4),
        "suggested_stake_pct": round(
            compute_suggested_stake_pct(scaled, values["max_exposure_pct"]), 4
        ),
    }


CHECKS: dict[str, Callable[[EvalScenario], dict[str, Any]]] = {
    "verdict": _verdict,
    "appetite": _by_appetite,
    "bet_slip": _bet_slip,
    "claim": _claim,
    "guardrails": _guardrails,
    "routing": _routing,
    "correlation": _correlation,
    "kelly": _kelly,
}


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _matches(name: str, expected: Any, actual: Any) -> bool:
    if name == "categories_include":
        return set(expected) <= set(actual)
    if _is_number(expected) and _is_number(actual):
        tolerance = FRACTION_TOLERANCE if name in FRACTIONS else TOLERANCE
        # The small extra absorbs floating point noise at the limit itself.
        return math.isclose(expected, actual, rel_tol=0, abs_tol=tolerance + 1e-9)
    return bool(expected == actual)


def run_scenario(scenario: EvalScenario) -> ScenarioResult:
    """Run one scenario. An exception counts as a failure and is never raised."""
    try:
        actual = CHECKS[scenario.category](scenario)
        differences = [
            f"{name}: expected {expected}, got {actual[name]}"
            for name, expected in scenario.expected.items()
            if not _matches(name, expected, actual[name])
        ]
    except Exception as error:
        detail = f"error: {type(error).__name__}: {error}"
        return ScenarioResult(scenario.id, False, scenario.category, detail, {})
    return ScenarioResult(
        scenario.id, not differences, scenario.category, "; ".join(differences) or "ok", actual
    )


def run_all(scenarios: list[EvalScenario]) -> list[ScenarioResult]:
    """Run all scenarios, except those marked `skip`."""
    return [run_scenario(scenario) for scenario in scenarios if not scenario.skip]


def summarize(results: list[ScenarioResult], skipped: int = 0) -> dict[str, Any]:
    """Return the counts and the pass rate. Skipped scenarios are not part of `total`."""
    by_category: dict[str, dict[str, int]] = {}
    for result in results:
        counts = by_category.setdefault(result.category, {"total": 0, "passed": 0, "failed": 0})
        counts["total"] += 1
        counts["passed" if result.passed else "failed"] += 1
    total, passed = len(results), sum(result.passed for result in results)
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "skipped": skipped,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "by_category": by_category,
    }
