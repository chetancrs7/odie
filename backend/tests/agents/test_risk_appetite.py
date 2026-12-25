"""Tests for the thresholds that follow the user's risk appetite."""

from typing import Any

import pytest

from app.agents import llm
from app.agents.nodes import risk_manager, synthesizer
from app.agents.nodes.risk_manager import (
    Appetite,
    _compute_risk,
    resolve_appetite,
    thresholds_for,
)
from app.agents.state import OdyxState, new_state
from app.core.config import get_settings
from tests.agents.fake_llm import FakeStructuredLLM
from tests.agents.samples import MATCH_ID, make_data

APPETITES: tuple[Appetite, ...] = ("conservative", "balanced", "aggressive")


def recommend(ev_pct: float, conf: float, movement_type: str = "sharp") -> list[str]:
    """Return the recommendations for the three appetites."""
    prob = (100 + ev_pct) / 200
    return [
        _compute_risk(prob, 2.0, movement_type, conf, appetite=appetite)[0]
        for appetite in APPETITES
    ]


@pytest.mark.parametrize(
    ("ev_pct", "conf", "expected"),
    [
        (4.5, 0.75, ["VALUE", "VALUE", "VALUE"]),
        (3.5, 0.75, ["VALUE", "VALUE", "VALUE"]),
        (2.5, 0.65, ["WAIT", "VALUE", "VALUE"]),
        (2.5, 0.75, ["WAIT", "VALUE", "VALUE"]),
        (1.2, 0.55, ["WAIT", "WAIT", "VALUE"]),
        (0.5, 0.9, ["WAIT", "WAIT", "WAIT"]),
        # An aggressive user never gets a harsher answer than a balanced one.
        (1.5, 0.45, ["WAIT", "WAIT", "WAIT"]),
        (-1.5, 0.9, ["WAIT", "WAIT", "WAIT"]),
        # A losing price is not judged more mildly for a conservative user.
        (-2.5, 0.9, ["TRAP_PASS", "TRAP_PASS", "TRAP_PASS"]),
        # Enough value, but not enough confidence
        (3.5, 0.65, ["TRAP_PASS", "VALUE", "VALUE"]),
    ],
)
def test_value_and_wait_depend_on_the_appetite(
    ev_pct: float, conf: float, expected: list[str]
) -> None:
    assert recommend(ev_pct, conf) == expected


@pytest.mark.parametrize("ev_pct", [-5, 0, 10])
def test_trap_and_no_signal_do_not(ev_pct: float) -> None:
    assert recommend(ev_pct, 0.8, "trap") == ["TRAP_PASS"] * 3
    assert recommend(ev_pct, 0.9, "none") == ["NO_SIGNAL"] * 3
    assert recommend(ev_pct, 0.3) == ["NO_SIGNAL"] * 3


def test_balanced_is_the_default() -> None:
    assert _compute_risk(0.55, 1.90, "sharp", 0.7) == _compute_risk(
        0.55, 1.90, "sharp", 0.7, appetite="balanced"
    )


def test_thresholds_can_be_overridden() -> None:
    assert _compute_risk(0.55, 2.0, "sharp", 0.9, thresholds=(20, 0.5))[0] == "WAIT"


@pytest.mark.parametrize(
    ("profile", "expected"),
    [
        (None, "balanced"),
        ({}, "balanced"),
        ({"risk_appetite": None}, "balanced"),
        ({"risk_appetite": "invalid"}, "balanced"),
        ("text", "balanced"),
        *[({"risk_appetite": appetite}, appetite) for appetite in APPETITES],
    ],
    ids=str,
)
def test_resolve_appetite(profile: Any, expected: str) -> None:
    assert resolve_appetite(profile) == expected


def test_thresholds_come_from_the_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    fields = type(get_settings()).model_fields
    defaults = [
        (fields[f"risk_{name}_min_ev_pct"].default, fields[f"risk_{name}_min_conf"].default)
        for name in APPETITES
    ]
    assert defaults == [(3.0, 0.7), (2.0, 0.6), (1.0, 0.5)]

    monkeypatch.setattr(get_settings(), "risk_conservative_min_ev_pct", 6.0)
    monkeypatch.setattr(get_settings(), "risk_conservative_min_conf", 0.8)
    assert thresholds_for("conservative") == (6.0, 0.8)
    assert recommend(5, 0.9)[0] == "WAIT"


def state_for(profile: dict[str, Any] | None) -> OdyxState:
    state = new_state(MATCH_ID, "1x2_home")
    state.update(make_data([2.1, 2.0]))  # type: ignore[typeddict-item]
    state["user_profile"] = profile
    state["quant_baseline"] = {"selection_prob": 0.5125}
    state["movement_analysis"] = {"type": "sharp", "confidence": 0.65}
    return state


async def test_node_explains_the_applied_appetite(monkeypatch: pytest.MonkeyPatch) -> None:
    model = FakeStructuredLLM()
    monkeypatch.setattr(llm, "get_deep_llm", lambda: model)

    result = await risk_manager.run(state_for({"risk_appetite": "conservative"}))

    # The canned answer of the LLM has no appetite and other numbers.
    assessment = result["risk_assessment"]
    assert (assessment["appetite"], assessment["recommendation"]) == ("conservative", "WAIT")
    assert "ev=+2.50% appetite=conservative" in result["trace"][0]["summary"]
    assert "appetite=conservative" in model.prompts[0]
    assert "min_ev_pct=3.0" in model.prompts[0] and "min_conf=0.7" in model.prompts[0]


async def test_appetite_is_set_for_guests_and_without_an_llm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_llm() -> None:
        raise llm.LLMConfigError("no key")

    monkeypatch.setattr(llm, "get_deep_llm", no_llm)

    assessment = (await risk_manager.run(state_for(None)))["risk_assessment"]

    assert (assessment["appetite"], assessment["recommendation"]) == ("balanced", "VALUE")


@pytest.mark.parametrize("profile", [None, {"risk_appetite": "aggressive", "books": ["Secret"]}])
async def test_writer_sees_only_the_appetite(
    monkeypatch: pytest.MonkeyPatch, profile: dict[str, Any] | None
) -> None:
    model = FakeStructuredLLM()
    monkeypatch.setattr(llm, "get_deep_llm", lambda: model)

    await synthesizer.run(state_for(profile))

    assert ('"risk_appetite": "aggressive"' in model.prompts[0]) is (profile is not None)
    assert "Secret" not in model.prompts[0]
