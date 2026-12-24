"""The state that flows through the graph."""

from datetime import UTC, datetime
from typing import Any, Literal, NotRequired, TypedDict

DepthMode = Literal["quick", "deep"]


class MatchInfo(TypedDict):
    id: str
    external_id: str
    league: str
    home_team: str
    away_team: str
    kickoff_iso: str
    status: str


class OddsTickRef(TypedDict):
    market: str
    bookmaker: str
    price: str  # decimal odds with 3 decimals
    timestamp_iso: str
    is_opening: bool
    is_closing: bool


class NewsItemRef(TypedDict):
    id: int
    source: str
    title: str
    body: str
    url: str | None
    published_at_iso: str
    similarity: NotRequired[float]  # only in related_news


class OdyxState(TypedDict, total=False):
    # Input, set by the caller
    match_id: str
    selection: str  # a member of MARKET_GROUPS
    depth_mode: DepthMode
    user_id: str | None
    user_claim: str | None
    bet_context: dict[str, Any] | None  # {selection, user_odds, stake, bet_type, legs}

    # Loaded context
    user_profile: dict[str, Any] | None
    match_info: MatchInfo | None

    # Data
    odds_history: list[OddsTickRef]  # ticks of the analyzed selection, oldest first
    market_context_ticks: list[OddsTickRef]  # ticks of every selection in its market
    news_items: list[NewsItemRef]
    related_news: list[NewsItemRef]  # about other matches in the league
    precedents: list[dict[str, Any]]  # similar past movements

    # Computed. The dicts are dumps of the models in schemas.py.
    quant_baseline: dict[str, Any] | None  # see nodes/quant.py
    movement_analysis: dict[str, Any] | None  # MovementVerdict
    citation_objects: list[dict[str, Any]]  # the items that movement_analysis cites
    claim_analysis: dict[str, Any] | None  # ClaimAnalysis
    portfolio_assessment: dict[str, Any] | None  # PortfolioAssessment
    risk_assessment: dict[str, Any] | None  # RiskAssessment
    final_report: dict[str, Any] | None  # FinalReport

    # Meta. Nodes return these lists in full, with their own entry added.
    trace: list[dict[str, Any]]  # NodeTrace
    errors: list[str]
    started_at: str


MARKET_GROUPS: dict[str, list[str]] = {
    "1x2": ["1x2_home", "1x2_draw", "1x2_away"],
    "ou25": ["ou25_over", "ou25_under"],
    "btts": ["btts_yes", "btts_no"],
}
SELECTIONS: tuple[str, ...] = tuple(
    selection for group in MARKET_GROUPS.values() for selection in group
)


def market_group_of(selection: str) -> str:
    """Return the market of a selection: 1x2, ou25 or btts. Raises ValueError if unknown."""
    for group, members in MARKET_GROUPS.items():
        if selection in members:
            return group
    raise ValueError(f"unknown selection {selection!r}")


def selection_direction(selection: str) -> str:
    """Return the side of a selection, e.g. home for 1x2_home."""
    return selection.removeprefix(f"{market_group_of(selection)}_")


def new_state(
    match_id: str,
    selection: str,
    depth_mode: DepthMode = "deep",
    user_id: str | None = None,
    user_claim: str | None = None,
    bet_context: dict[str, Any] | None = None,
) -> OdyxState:
    """Return the initial state for one run, with every field set."""
    return OdyxState(
        match_id=match_id,
        selection=selection,
        depth_mode=depth_mode,
        user_id=user_id,
        user_claim=user_claim,
        bet_context=bet_context,
        user_profile=None,
        match_info=None,
        odds_history=[],
        market_context_ticks=[],
        news_items=[],
        related_news=[],
        precedents=[],
        quant_baseline=None,
        movement_analysis=None,
        citation_objects=[],
        claim_analysis=None,
        portfolio_assessment=None,
        risk_assessment=None,
        final_report=None,
        trace=[],
        errors=[],
        started_at=datetime.now(UTC).isoformat(),
    )
