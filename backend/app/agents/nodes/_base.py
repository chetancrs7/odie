"""The contract that every node follows: record a trace entry and never raise."""

import functools
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from app.agents.odds import Movement, measure_movement
from app.agents.schemas import NodeTrace
from app.agents.state import OdyxState

logger = logging.getLogger(__name__)


class NodeRun(Protocol):
    """The signature that LangGraph expects of a node."""

    async def __call__(self, state: OdyxState) -> dict[str, Any]: ...


@dataclass
class NodeResult:
    """What a node produced."""

    # The state fields to change, without trace and errors
    update: dict[str, Any]
    # One line for the trace
    summary: str
    # Failures that the node recovered from
    errors: list[str] = field(default_factory=list)


def describe_error(error: Exception) -> str:
    """Return the error type and the first line of its message."""
    message = str(error).strip().partition("\n")[0][:200]
    return f"{type(error).__name__}: {message}" if message else type(error).__name__


def node(
    name: str, fallback: dict[str, Any]
) -> Callable[[Callable[[OdyxState], Awaitable[NodeResult]]], NodeRun]:
    """Turn a function that returns a NodeResult into a graph node.

    `fallback` is the state update if the function raises, so that the graph can continue.
    """

    def decorate(function: Callable[[OdyxState], Awaitable[NodeResult]]) -> NodeRun:
        @functools.wraps(function)
        async def run(state: OdyxState) -> dict[str, Any]:
            started_at = datetime.now(UTC)
            started = time.perf_counter()
            try:
                result = await function(state)
            except Exception as error:
                reason = describe_error(error)
                logger.warning("Node %s failed: %s", name, reason)
                logger.debug("Traceback of node %s", name, exc_info=True)
                result = NodeResult(dict(fallback), f"error: {reason}", [reason])
            entry = NodeTrace(
                node=name,
                started_at=started_at.isoformat(),
                duration_ms=round((time.perf_counter() - started) * 1000),
                summary=result.summary,
                status="error" if result.errors else "ok",
            )
            update = {**result.update, "trace": [*state.get("trace", []), entry.model_dump()]}
            if result.errors:
                errors = [f"{name}: {error}" for error in result.errors]
                update["errors"] = [*state.get("errors", []), *errors]
            return update

        return run

    return decorate


def match_label(state: OdyxState) -> str:
    """Return e.g. `Arsenal vs Chelsea (EPL), kickoff 2025-01-01T15:00:00+00:00`."""
    match = state.get("match_info")
    if not match:
        return "unknown match"
    return (
        f"{match['home_team']} vs {match['away_team']} ({match['league']}), "
        f"kickoff {match['kickoff_iso']}"
    )


def movement_text(movement: Movement | None) -> str:
    """Describe a movement for a prompt."""
    if movement is None:
        return "no price data"
    return (
        f"opening {movement.opening_price:.3f}, current {movement.current_price:.3f}, "
        f"min {movement.min_price:.3f}, max {movement.max_price:.3f}, "
        f"movement_pct {movement.movement_pct:.1%} (at {movement.bookmaker}, "
        f"where it moved most), {movement.n_ticks} ticks from all bookmakers"
    )


def state_movement(state: OdyxState) -> Movement | None:
    """Measure the movement of the analyzed selection."""
    return measure_movement(state.get("odds_history", []))


def checked_claim(state: OdyxState) -> dict[str, Any] | None:
    """Return the analysis of the user's claim, or None if there is no usable one."""
    claim = state.get("claim_analysis")
    if not claim or claim["status"] in ("not_implemented", "skipped", "error"):
        return None
    return claim


def claim_citations(state: OdyxState) -> list[dict[str, Any]]:
    """Return the news that matches the user's claim, in the form of the report's citations."""
    return [
        {
            "kind": "claim_news",
            "index": item.get("id"),
            "source": item.get("source"),
            "title": item.get("title"),
            "url": item.get("url"),
            "published_at": item.get("published_at_iso"),
        }
        for item in (checked_claim(state) or {}).get("matched_news", [])
    ]


def to_json(value: Any) -> str:
    """Format a value for a prompt."""
    return json.dumps(value, indent=2, ensure_ascii=False)
