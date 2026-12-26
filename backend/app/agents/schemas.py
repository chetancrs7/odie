"""Structured outputs of the nodes. The descriptions are part of the schema sent to the LLM."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field

from app.agents.state import MatchInfo, NewsItemRef, OddsTickRef

__all__ = [
    "ClaimAnalysis",
    "ClaimExplanation",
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
Text400 = Annotated[str, *_limit(400)]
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
    """Whether a user's claim is already in the price. See app/services/claim_check.py."""

    status: Literal[
        "not_implemented",
        "already_priced_in",
        "partially_priced_in",
        "not_priced_in",
        "no_evidence",
        "error",
        "skipped",
    ]
    claim_text: str
    # How sure the classification is, not how likely the claim is true
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    reasoning: str = ""
    published_at_iso: str | None = None
    line_moved_at_iso: str | None = None
    # Positive: the line moved after the news. Negative: before.
    gap_minutes: float | None = None
    move_pct: float | None = None
    matched_news: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    remaining_uncertainty: str = ""


class ClaimExplanation(BaseModel):
    """What the LLM adds to a ClaimAnalysis."""

    reasoning: Text400 = Field(
        description="1-2 sentence natural-language explanation of the deterministic "
        "classification. Do not contradict it. Do not claim a future outcome. "
        "At most 400 characters."
    )
    remaining_uncertainty: Text200 = Field(
        description="One short sentence on what is still uncertain about the claim or its "
        "pricing. At most 200 characters."
    )


class GuardrailVerdict(BaseModel):
    """What the LLM classifier says about a user's claim. See app/core/guardrails.py."""

    allowed: bool = Field(
        description="True if the input is a legitimate user claim about a match; "
        "False if it should be blocked."
    )
    categories: list[str] = Field(
        default_factory=list,
        description="If not allowed, one or more of: prompt_injection, certainty_request, "
        "manipulation, off_topic, other.",
    )
    reason: Text200 = Field(
        description="One short sentence explaining the decision, at most 200 characters."
    )


class PortfolioAssessment(BaseModel):
    """The user's own bet compared with the market. See app/services/bet_slip.py."""

    # multi_partial: a bet with several legs, of which only the correlation is assessed
    status: Literal["not_implemented", "ok", "multi_partial", "error", "skipped"]
    selection: str | None = None
    user_odds: float | None = None
    best_odds: float | None = None
    value_lost_pct: float | None = None
    ev_pct: float | None = None
    ev_best_pct: float | None = None
    # Fractions of the bankroll: 0.02 is 2%
    kelly_fraction_raw: float | None = None
    kelly_fraction: float | None = None
    suggested_stake: float | None = None  # deprecated: use suggested_stake_amount
    suggested_stake_pct: float | None = None
    suggested_stake_amount: float | None = None
    current_stake_pct: float | None = None
    over_exposure: bool = False
    bet_type: str | None = None
    legs_count: int = 0
    appetite: str | None = None
    bankroll_band: str | None = None
    correlation_flags: list[dict[str, Any]] = Field(default_factory=list)
    mutually_exclusive: bool = False
    notes: list[str] = Field(default_factory=list)
    summary: str = ""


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
