"""Tests for the command line runner, with the graph replaced."""

import json
from typing import Any

import pytest

from app.agents import graph
from app.agents.state import OdyxState
from app.core.config import get_settings
from app.mcp_server import client as mcp_client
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
    "citations": [
        {"kind": "news", "index": 0, "source": "BBC", "title": "Out", "url": None},
        {
            "kind": "precedent",
            "index": 2,
            "summary": "Steam move",
            "movement_type": "sharp",
            "league": "EPL",
        },
    ],
}
TRACE = [{"node": "synthesizer", "duration_ms": 12, "status": "ok", "summary": "done"}]


@pytest.fixture(autouse=True)
def mcp_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the start and stop of the MCP server, and return a log of them."""
    log: list[str] = []

    async def init(timeout_seconds: int | None = None) -> None:
        log.append(f"init {timeout_seconds}")

    async def close() -> None:
        log.append("close")

    monkeypatch.setattr(mcp_client, "init_mcp_client", init)
    monkeypatch.setattr(mcp_client, "close_mcp_client", close)
    return log


@pytest.fixture
def received(monkeypatch: pytest.MonkeyPatch) -> list[OdyxState]:
    """Replace the graph, and return the states that it is given."""
    states: list[OdyxState] = []

    async def fake_run_graph(state: OdyxState, **_: Any) -> OdyxState:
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
    for text in (
        "verdict     WAIT",
        "synthesizer",
        "Bull case",
        "[1] news: BBC: Out",
        "[2] precedent: Steam",
    ):
        assert text in output


def test_usage_line_keeps_the_json_clean(
    received: list[OdyxState], capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main([*ARGS, "--json"])
    captured = capsys.readouterr()
    json.loads(captured.out)
    line = "[usage] input_tokens=0 output_tokens=0 cost_usd_est=$0.000000 calls=0"
    assert f"{line} langfuse_trace_id=disabled" in captured.err


@pytest.mark.parametrize(("flags", "enabled"), [([], True), (["--no-langfuse"], False)])
def test_no_langfuse_flag(
    received: list[OdyxState], monkeypatch: pytest.MonkeyPatch, flags: list[str], enabled: bool
) -> None:
    settings = get_settings()
    # Without keys, so nothing is traced.
    monkeypatch.setattr(settings, "langfuse_enabled", True)
    cli.main([*ARGS, *flags])
    assert settings.langfuse_enabled is enabled


def test_langfuse_flag_without_keys_warns(
    received: list[OdyxState], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(get_settings(), "langfuse_enabled", False)
    assert cli.main([*ARGS, "--langfuse"]) == 0
    assert "Langfuse is off" in capsys.readouterr().err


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
    async def failing(state: OdyxState, **_: Any) -> OdyxState:
        return {**state, "final_report": REPORT, "errors": ["quant: broken"]}  # type: ignore[typeddict-item]

    monkeypatch.setattr(graph, "run_graph", failing)
    assert cli.main([*ARGS, "--json"]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)["errors"] == ["quant: broken"]
    assert "ERROR quant: broken" in captured.err


def test_mcp_server_runs_around_the_graph(received: list[OdyxState], mcp_calls: list[str]) -> None:
    assert cli.main([*ARGS, "--mcp-timeout", "5"]) == 0
    assert mcp_calls == ["init 5", "close"]


def test_no_mcp_flag(received: list[OdyxState], mcp_calls: list[str]) -> None:
    assert cli.main([*ARGS, "--no-mcp"]) == 0
    assert len(received) == 1
    assert mcp_calls == []


def test_disabled_mcp_server(
    received: list[OdyxState], mcp_calls: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "mcp_server_enabled", False)
    assert cli.main(ARGS) == 0
    assert mcp_calls == []


def test_graph_still_runs_when_the_mcp_server_fails(
    received: list[OdyxState],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    async def fail(timeout_seconds: int | None = None) -> None:
        raise TimeoutError("too slow")

    monkeypatch.setattr(mcp_client, "init_mcp_client", fail)
    cli.main(ARGS)
    assert len(received) == 1
    assert "The MCP server did not start (TimeoutError: too slow)" in capsys.readouterr().err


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
