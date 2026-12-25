"""Request and response bodies.

Timestamps are ISO 8601 strings in UTC. `confidence` is a number with up to 4 decimals and
`ev_pct` one with up to 2. Odds are strings with 3 decimals, e.g. "1.900".
"""

import json
from typing import Annotated, Any, Literal, get_args
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

Selection = Literal[
    "1x2_home", "1x2_draw", "1x2_away", "ou25_over", "ou25_under", "btts_yes", "btts_no"
]
SELECTIONS: tuple[str, ...] = get_args(Selection)
MarketGroup = Literal["1x2", "ou25", "btts"]
DepthMode = Literal["quick", "deep"]

MAX_LEGS_LENGTH = 4000


# --- Analyze ---
class BetContextIn(BaseModel):
    """The bet that the user is considering."""

    # The database stores at most 999.999, after rounding to 3 decimals.
    user_odds: float = Field(gt=1.0, le=999.99)
    stake: float | None = Field(default=None, gt=0, le=1_000_000)
    bet_type: Literal["single", "multi"] = "single"
    legs: list[dict[str, Any]] | None = Field(default=None, max_length=5)

    @field_validator("legs")
    @classmethod
    def legs_can_be_stored(cls, legs: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
        # Postgres rejects NaN and NUL characters in JSON, which would lose a finished analysis.
        text = json.dumps(legs, allow_nan=False)
        if len(text) > MAX_LEGS_LENGTH:
            raise ValueError(f"must be at most {MAX_LEGS_LENGTH} characters of JSON")
        if "\\u0000" in text:
            raise ValueError("must not contain NUL characters")
        return legs


class AnalyzeRequest(BaseModel):
    match_id: UUID
    selection: Selection
    depth_mode: DepthMode = "deep"
    bet_context: BetContextIn | None = None
    user_claim: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def bet_and_claim_need_a_deep_analysis(self) -> "AnalyzeRequest":
        # Quick mode would ignore them without saying so.
        if self.depth_mode == "quick":
            if self.bet_context is not None:
                raise ValueError("bet_context requires depth_mode='deep'")
            if self.user_claim is not None:
                raise ValueError("user_claim requires depth_mode='deep'")
        return self


class AnalyzeResponse(BaseModel):
    analysis_id: str
    share_token: str
    verdict: str
    confidence: float
    ev_pct: float
    report: dict[str, Any]
    trace: list[dict[str, Any]] = []
    errors: list[str] = []


# --- Saved analyses ---
class AnalysisSummary(BaseModel):
    id: str
    match_id: str
    match_label: str
    league: str
    selection: str
    depth_mode: str
    verdict: str
    confidence: float | None
    ev_pct: float | None
    share_token: str | None
    created_at_iso: str


class AnalysisOut(AnalysisSummary):
    # The fields of a FinalReport, and `meta` with everything behind it
    report: dict[str, Any]
    latency_ms: int | None
    errors: list[str] = []
    # Sample data from the seed script, not a real analysis
    is_placeholder: bool = False


class AnalysisListResponse(BaseModel):
    items: list[AnalysisSummary]
    total: int


class ShareResponse(BaseModel):
    share_token: str
    share_path: str


# --- Matches and odds ---
class MarketOddsSummary(BaseModel):
    # The highest of the bookmakers' latest prices
    best_price: str
    best_bookmaker: str
    # The oldest stored price of any bookmaker
    opening_price: str
    # From the opening price to the best price
    movement_pct: float
    n_ticks: int


class MatchListItem(BaseModel):
    id: str
    external_id: str
    league: str
    home_team: str
    away_team: str
    kickoff_iso: str
    status: str
    created_at_iso: str
    updated_at_iso: str
    # Per market
    odds_summary: dict[str, MarketOddsSummary]


class MatchListResponse(BaseModel):
    items: list[MatchListItem]
    total: int


class MatchDetailOut(MatchListItem):
    # Latest price per market and bookmaker
    markets_prices: dict[str, dict[str, str]]


class OddsTickOut(BaseModel):
    market: str
    bookmaker: str
    price: str
    timestamp_iso: str
    is_opening: bool
    is_closing: bool


class TickSummary(BaseModel):
    opening_price: float | None
    current_price: float | None
    min_price: float | None
    max_price: float | None
    movement_pct: float | None
    direction: Literal["up", "down", "flat"]
    n_ticks: int


class OddsHistoryResponse(BaseModel):
    match_id: str
    market: str | None
    market_group: str | None
    markets: list[str]
    bookmaker: str | None
    ticks: list[OddsTickOut]
    # Has prices only if the ticks are of one market. Prices of different markets do not compare.
    summary: TickSummary
    # Per market that has ticks
    summaries: dict[str, TickSummary]
    bookmakers: list[str]


# --- Board ---
class BoardMatchInfo(BaseModel):
    id: str
    league: str
    home_team: str
    away_team: str
    kickoff_iso: str
    status: str


class BoardLatestAnalysis(BaseModel):
    analysis_id: str
    selection: str
    verdict: str
    confidence: float | None
    ev_pct: float | None
    share_token: str | None
    created_at_iso: str
    is_placeholder: bool


class BoardItem(BaseModel):
    match: BoardMatchInfo
    has_analysis: bool
    latest_analysis: BoardLatestAnalysis | None


class BoardResponse(BaseModel):
    items: list[BoardItem]


# --- Auth ---
class GuestTokenResponse(BaseModel):
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int
    subject: str


class MeResponse(BaseModel):
    subject: str
    is_guest: bool
    roles: list[str]
    token_type: str
    expires_at: int | None


# --- Profile ---
RiskAppetite = Literal["conservative", "balanced", "aggressive"]
ShortText = Annotated[str, Field(max_length=64)]


class UserProfileIn(BaseModel):
    """The defaults are the same as those of the database columns."""

    risk_appetite: RiskAppetite = "balanced"
    bankroll_band: Literal["small", "medium", "large"] | None = None
    # Fraction of the bankroll: 0.02 is 2%. Stored with 3 decimals.
    max_exposure_pct: float = Field(default=0.02, ge=0.005, le=0.10)
    books: list[ShortText] = Field(default_factory=list, max_length=10)
    leagues: list[ShortText] = Field(default_factory=list, max_length=10)
    depth_default: DepthMode = "deep"


class UserProfileOut(BaseModel):
    user_id: str
    risk_appetite: str
    bankroll_band: str | None
    max_exposure_pct: float
    books: list[str]
    leagues: list[str]
    depth_default: str
    # Null if the profile was never saved
    created_at_iso: str | None = None
    updated_at_iso: str | None = None


# --- Internal ---
class InternalIngestRequest(BaseModel):
    force_synthetic: bool = False


class InternalIngestResponse(BaseModel):
    summary: dict[str, Any]
