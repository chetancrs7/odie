"""The graph: which node runs when."""

from typing import Any, cast

from langgraph.graph import END, START, StateGraph

from app.agents.nodes import (
    claim_analyst,
    data_hunter,
    line_analyst,
    load_user_context,
    no_signal,
    portfolio_risk,
    quant,
    quick_verdict,
    risk_manager,
    synthesizer,
)
from app.agents.odds import has_sufficient_data
from app.agents.state import OdyxState
from app.core.config import get_settings


def _has_sufficient_data(state: OdyxState) -> bool:
    return has_sufficient_data(state.get("odds_history", []))


def _can_check_claim(state: OdyxState) -> bool:
    """Return whether there is a claim, and enough ticks to say whether the odds moved."""
    ticks = state.get("odds_history", [])
    return bool(state.get("user_claim")) and len(ticks) >= get_settings().movement_min_ticks


def route_after_data_hunter(state: OdyxState) -> str:
    if not _has_sufficient_data(state):
        # A flat line is what makes a claim interesting: the news may not be in the price yet.
        if state.get("depth_mode") != "quick" and _can_check_claim(state):
            return "claim_analyst"
        return "no_signal"
    if state.get("depth_mode") == "quick":
        return "quick_verdict"
    return "quant"


def route_after_line_analyst(state: OdyxState) -> str:
    if state.get("user_claim"):
        return "claim_analyst"
    return _route_to_decision(state)


def route_after_claim_analyst(state: OdyxState) -> str:
    # The same check as after data_hunter, so a flat line ends where it would without a claim.
    if not _has_sufficient_data(state):
        return "no_signal"
    return _route_to_decision(state)


def _route_to_decision(state: OdyxState) -> str:
    if state.get("bet_context"):
        return "portfolio_risk"
    return "risk_manager"


def route_after_portfolio_risk(state: OdyxState) -> str:
    return "risk_manager"


def build_graph() -> Any:
    """Return the compiled graph."""
    graph = StateGraph(OdyxState)
    graph.add_node("load_user_context", load_user_context.run)
    graph.add_node("data_hunter", data_hunter.run)
    graph.add_node("quick_verdict", quick_verdict.run)
    graph.add_node("quant", quant.run)
    graph.add_node("line_analyst", line_analyst.run)
    graph.add_node("claim_analyst", claim_analyst.run)
    graph.add_node("portfolio_risk", portfolio_risk.run)
    graph.add_node("risk_manager", risk_manager.run)
    graph.add_node("synthesizer", synthesizer.run)
    graph.add_node("no_signal", no_signal.run)

    graph.add_edge(START, "load_user_context")
    graph.add_edge("load_user_context", "data_hunter")
    graph.add_conditional_edges(
        "data_hunter",
        route_after_data_hunter,
        ["no_signal", "quick_verdict", "quant", "claim_analyst"],
    )
    graph.add_edge("quant", "line_analyst")
    graph.add_conditional_edges(
        "line_analyst",
        route_after_line_analyst,
        ["claim_analyst", "portfolio_risk", "risk_manager"],
    )
    graph.add_conditional_edges(
        "claim_analyst",
        route_after_claim_analyst,
        ["portfolio_risk", "risk_manager", "no_signal"],
    )
    graph.add_conditional_edges("portfolio_risk", route_after_portfolio_risk, ["risk_manager"])
    graph.add_edge("risk_manager", "synthesizer")
    graph.add_edge("synthesizer", END)
    graph.add_edge("quick_verdict", END)
    graph.add_edge("no_signal", END)
    return graph.compile().with_config(recursion_limit=get_settings().langgraph_recursion_limit)


GRAPH = build_graph()


def get_graph() -> Any:
    """Return the shared compiled graph."""
    return GRAPH


async def run_graph(state: OdyxState, *, callbacks: list[Any] | None = None) -> OdyxState:
    """Run the graph to the end and return the final state."""
    config = {"callbacks": callbacks} if callbacks else None
    return cast(OdyxState, await get_graph().ainvoke(state, config=config))
