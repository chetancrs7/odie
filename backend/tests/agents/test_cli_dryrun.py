"""Tests for the command line runner, with the graph replaced."""

import json

import pytest

from app.agents import graph
from app.agents.state import OdyxState
from scripts import run_graph as cli

ARGS = ["--match-id", "00000000-0000-0000-0000-000000000000", "--selection", "1x2_home"]

REPORT = {
    "verdict": "WAIT",
    "confidence": 0.5,
    "ev_pct": -1.2,
    "summary": "Fair price — nothing to do.",
    "narrative": "## Verdict\nWait.",
    "bull_case": ["Sharp books moved."],
    "bear_case": [],
    "risk_notes": [],
    "citations": [{"index": 0, "source": "BBC", "title": "Out", "url": None, "published_at": ""}],
}
TRACE = [{"node": "synthesizer", "duration_ms": 12, "status": "ok", "summary": "done"}]


@pytest.fixture
def received(monkeypatch: pytest.MonkeyPatch) -> list[OdyxState]:
    """Replace the graph, and return the states that it is given."""
    states: list[OdyxState] = []

    async def fake_run_graph(state: OdyxState) -> OdyxState:
        states.append(state)
        return {**state, "final_report": REPORT, "trace": TRACE}  # type: ignore[typeddict-item]

    monkeypatch.setattr(graph, "run_graph", fake_run_graph)
    return states


def test_json_output(received: list[OdyxState], capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([*ARGS, "--json"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["final_report"] == REPORT
    assert output["trace"] == TRACE
    assert output["errors"] == []


def test_text_output(received: list[OdyxState], capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(ARGS) == 0
    output = capsys.readouterr().out
    for text in ("verdict     WAIT", "synthesizer", "Bull case", "[news:0] BBC: Out"):
        assert text in output


def test_options_reach_the_graph(received: list[OdyxState]) -> None:
    options = ["--depth", "quick", "--claim", "striker out", "--bet-odds", "1.9"]
    cli.main([*ARGS, *options, "--bet-stake", "10", "--json"])
    (state,) = received
    assert state["depth_mode"] == "quick"
    assert state["user_claim"] == "striker out"
    assert state["bet_context"] == {
        "selection": "1x2_home",
        "user_odds": 1.9,
        "stake": 10,
        "bet_type": "single",
    }


def test_errors_give_exit_code_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def failing(state: OdyxState) -> OdyxState:
        return {**state, "final_report": REPORT, "errors": ["quant: broken"]}  # type: ignore[typeddict-item]

    monkeypatch.setattr(graph, "run_graph", failing)
    assert cli.main([*ARGS, "--json"]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)["errors"] == ["quant: broken"]
    assert "ERROR quant: broken" in captured.err


@pytest.mark.parametrize(
    "args",
    [
        [],
        ARGS[:2],
        [*ARGS[:3], "corners"],
        [*ARGS, "--bet-stake", "5"],
        [*ARGS, "--bet-odds", "0.9"],
    ],
)
def test_invalid_arguments(args: list[str]) -> None:
    with pytest.raises(SystemExit) as error:
        cli.main(args)
    assert error.value.code == 2
