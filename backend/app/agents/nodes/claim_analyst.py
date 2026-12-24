"""Check a user's claim against the odds. A stub until feat/claim-check; no LLM."""

from app.agents.nodes._base import NodeResult, node
from app.agents.schemas import ClaimAnalysis
from app.agents.state import OdyxState


@node("claim_analyst", fallback={"claim_analysis": None})
async def run(state: OdyxState) -> NodeResult:
    analysis = ClaimAnalysis(
        status="not_implemented",
        claim_text=state.get("user_claim") or "",
        remaining_uncertainty="Full claim analysis is implemented in feat/claim-check.",
    )
    return NodeResult(
        {"claim_analysis": analysis.model_dump()}, "stub: claim analysis not implemented yet"
    )
