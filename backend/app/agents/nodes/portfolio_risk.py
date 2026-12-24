"""Compare the user's own bet with the market. A stub until feat/bet-slip; no LLM."""

from app.agents.nodes._base import NodeResult, node
from app.agents.schemas import PortfolioAssessment
from app.agents.state import OdyxState


@node("portfolio_risk", fallback={"portfolio_assessment": None})
async def run(state: OdyxState) -> NodeResult:
    bet = state.get("bet_context") or {}
    assessment = PortfolioAssessment(status="not_implemented", user_odds=bet.get("user_odds"))
    return NodeResult(
        {"portfolio_assessment": assessment.model_dump()},
        "stub: portfolio risk not implemented yet",
    )
