"""Structured outputs of the nodes. The descriptions are part of the schema sent to the LLM."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field

from app.agents.state import MatchInfo, NewsItemRef, OddsTickRef

__all__ = [
    "ClaimAnalysis",
    "FinalReport",
    "MatchInfo",
    "MovementVerdict",
    "NewsItemRef",
    "NodeTrace",
    "OddsTickRef",
    "PortfolioAssessment",
    "QuantInputRef",
    "RiskAssessment",
]

Recommendation = Literal["VALUE", "TRAP_PASS", "WAIT", "NO_SIGNAL"]
Confidence = Annotated[float, Field(ge=0.0, le=1.0)]


def _limit(length: int) -> tuple[BeforeValidator, Any]:
    """Shorten text to `length` instead of rejecting the whole answer over a few characters.

    The limit is left out of the JSON schema, because the API would enforce it by failing.
    """

    def shorten(value: Any) -> Any:
        if isinstance(value, str) and len(value) > length:
            return value[: length - 1].rstrip() + "…"
        return value

    def hide_limit(schema: dict[str, Any]) -> None:
        schema.pop("maxLength", None)

    return BeforeValidator(shorten), Field(max_length=length, json_schema_extra=hide_limit)


Text200 = Annotated[str, *_limit(200)]
Text500 = Annotated[str, *_limit(500)]
Text600 = Annotated[str, *_limit(600)]


class MovementVerdict(BaseModel):
    """Why the odds moved."""

    type: Literal["sharp", "public", "news", "trap", "reverse", "none"] = Field(
        description=(
            "Dominant explanation for why the odds moved. "
            "Use 'none' if movement is flat or unremarkable."
        )
    )
    direction: Literal["home", "away", "draw", "over", "under", "yes", "no", "none"] = Field(
        description="Which side the movement favors. 'none' if type=='none'."
    )
    confidence: Confidence = Field(description="Certainty in the type, not in the bet.")
    reasoning: Text600 = Field(description="At most 600 characters.")
    citations: list[str] = Field(
        default_factory=list,
        description="Items in the context, e.g. 'news:1', 'related_news:0' or 'precedent:0'.",
    )


class RiskAssessment(BaseModel):
    """The recommendation and the reasons for it."""

    recommendation: Recommendation
    confidence: Confidence
    ev_pct: float = Field(
        description="Expected value as percent of stake, e.g. -2.10 for -2.10%.",
    )
    reasoning: Text500 = Field(description="At most 500 characters.")
    risk_notes: list[str] = Field(default_factory=list)
    # Which thresholds applied. Analyses saved before this field existed do not have it.
    appetite: Literal["conservative", "balanced", "aggressive"] | None = None


class FinalReport(BaseModel):
    """What the user sees."""

    verdict: Recommendation
    confidence: Confidence
    ev_pct: float
    summary: Text200 = Field(
        description="1-2 sentence verdict summary, at most 200 characters.",
    )
    narrative: str = Field(
        description="Markdown narrative, 200-300 words. Sections: What happened, Why, Verdict."
    )
    bull_case: list[str] = Field(default_factory=list)
    bear_case: list[str] = Field(default_factory=list)
    risk_notes: list[str] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(
        default_factory=list, description="The cited items, see rag/citations.py."
    )


class ClaimAnalysis(BaseModel):
    """Whether a user's claim is already in the price. A stub until feat/claim-check."""

    status: Literal[
        "not_implemented",
        "already_priced_in",
        "partially_priced_in",
        "not_priced_in",
        "no_evidence",
    ]
    claim_text: str
    published_at_iso: str | None = None
    line_moved_at_iso: str | None = None
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    remaining_uncertainty: str = ""


class PortfolioAssessment(BaseModel):
    """The user's own bet compared with the market. A stub until feat/bet-slip."""

    status: Literal["not_implemented", "ok"]
    user_odds: float | None = None
    best_odds: float | None = None
    value_lost_pct: float | None = None
    kelly_fraction: float | None = None
    suggested_stake: float | None = None
    correlation_flags: list[str] = Field(default_factory=list)


class QuantInputRef(BaseModel):
    """The team_form values of one team, under the names that QuantInput expects."""

    form_5: float
    goals_for_5: float
    goals_against_5: float
    rest_days: int


class NodeTrace(BaseModel):
    """What one node did."""

    node: str
    started_at: str
    duration_ms: int
    summary: str
    status: Literal["ok", "error", "skipped"]
