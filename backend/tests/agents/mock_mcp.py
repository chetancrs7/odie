"""An in-memory stand-in for OdyxMCPClient."""

from typing import Any

from tests.agents.samples import MATCH_INFO, NEWS, make_data

FORM = {"form_5": 2.0, "goals_for_5": 1.6, "goals_against_5": 0.9, "rest_days": 7}


class MockMCPClient:
    """Returns the given data, records every call, and raises where told to."""

    def __init__(
        self,
        match_info: Any = None,
        odds_history: Any = None,
        market_context_ticks: Any = None,
        news_items: Any = None,
        home_form: dict[str, Any] | None = None,
        away_form: dict[str, Any] | None = None,
        precedents: list[dict[str, Any]] | None = None,
        related_news: list[dict[str, Any]] | None = None,
        raise_on: dict[str, Exception] | None = None,
    ) -> None:
        self.match_info = match_info
        self.odds_history = odds_history or []
        self.market_context_ticks = market_context_ticks or []
        self.news_items = news_items or []
        self.home_form = home_form
        self.away_form = away_form
        self.precedents = precedents or []
        self.related_news = related_news or []
        self.raise_on = raise_on or {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def set_prices(self, home_prices: list[float]) -> None:
        """Replace the odds with these prices for the home win."""
        data = make_data(home_prices)
        self.odds_history = data["odds_history"]
        self.market_context_ticks = data["market_context_ticks"]

    def calls_to(self, name: str) -> list[dict[str, Any]]:
        return [arguments for called, arguments in self.calls if called == name]

    def _record(self, name: str, **arguments: Any) -> None:
        self.calls.append((name, arguments))
        if name in self.raise_on:
            raise self.raise_on[name]

    async def get_match_info(self, match_id: str) -> Any:
        self._record("get_match_info", match_id=match_id)
        return self.match_info

    async def get_odds_history(self, match_id: str, market: str, limit: int = 50) -> Any:
        self._record("get_odds_history", match_id=match_id, market=market, limit=limit)
        return self.odds_history

    async def get_market_context_ticks(
        self, match_id: str, market_group: str, limit: int = 50
    ) -> Any:
        self._record(
            "get_market_context_ticks", match_id=match_id, market_group=market_group, limit=limit
        )
        return self.market_context_ticks

    async def get_team_news(self, match_id: str, limit: int = 10) -> Any:
        self._record("get_team_news", match_id=match_id, limit=limit)
        return self.news_items

    async def get_team_form(self, team_name: str, league_code: int) -> dict[str, Any]:
        self._record("get_team_form", team_name=team_name, league_code=league_code)
        is_home = self.match_info is not None and team_name == self.match_info["home_team"]
        form = self.home_form if is_home else self.away_form
        return {
            "found": False,
            "team_name": team_name,
            "league_code": league_code,
            **(form or {}),
        }

    async def search_precedents(
        self,
        query: str,
        k: int = 5,
        movement_type: str | None = None,
        league: str | None = None,
        keyword: str | None = None,
    ) -> list[dict[str, Any]]:
        self._record(
            "search_precedents",
            query=query,
            k=k,
            movement_type=movement_type,
            league=league,
            keyword=keyword,
        )
        return self.precedents

    async def search_news(
        self,
        query: str,
        k: int = 5,
        match_id: str | None = None,
        league: str | None = None,
        since_iso: str | None = None,
        exclude_match_id: str | None = None,
    ) -> list[dict[str, Any]]:
        self._record(
            "search_news",
            query=query,
            k=k,
            match_id=match_id,
            league=league,
            since_iso=since_iso,
            exclude_match_id=exclude_match_id,
        )
        return self.related_news

    async def list_tools(self) -> list[dict[str, str]]:
        return []


def make_precedent(summary: str, similarity: float) -> dict[str, Any]:
    return {
        "id": 1,
        "match_id": None,
        "league": "EPL",
        "movement_type": "sharp",
        "summary": summary,
        "similarity": similarity,
        "created_at_iso": "2025-03-01T00:00:00+00:00",
    }


def make_related_news(
    news_id: int, similarity: float = 0.5, match_id: str = "00000000-0000-0000-0000-000000000002"
) -> dict[str, Any]:
    return {
        "id": news_id,
        "match_id": match_id,
        "source": "ESPN",
        "title": "Arsenal keeper doubtful",
        "body": "The keeper missed training.",
        "url": f"https://example.com/news/{news_id}",
        "published_at_iso": "2025-03-14T09:00:00+00:00",
        "similarity": similarity,
    }


def make_default_mock() -> MockMCPClient:
    """Return a client with 3 home ticks, 2 news items, form for both teams and 2 precedents.

    There is no related news.
    """
    data = make_data([2.0, 1.95, 1.9])
    return MockMCPClient(
        match_info=MATCH_INFO,
        odds_history=data["odds_history"],
        market_context_ticks=data["market_context_ticks"],
        news_items=[NEWS, {**NEWS, "id": 12, "title": "Arsenal unchanged", "url": None}],
        home_form={"found": True, **FORM},
        away_form={"found": True, **FORM, "form_5": 1.0},
        precedents=[
            make_precedent("Sharp move: home odds dropped from 2.10 to 1.95", 0.52),
            make_precedent("Steam move across 3 sharp books", 0.41),
        ],
    )
