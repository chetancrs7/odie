"""Tests for turning citation strings into items."""

import pytest

from app.agents.rag.citations import validate_and_resolve_citations
from tests.agents.mock_mcp import make_precedent, make_related_news
from tests.agents.samples import NEWS

NEWS_ITEMS = [NEWS, {**NEWS, "url": None}]
RELATED = [make_related_news(50)]
PRECEDENTS = [make_precedent("Sharp move", 0.52)]


def resolve(*citations: str) -> tuple[list[str], list[str]]:
    """Return the resolved citations as strings, and the dropped ones."""
    resolved, dropped = validate_and_resolve_citations(citations, NEWS_ITEMS, RELATED, PRECEDENTS)
    return [f"{item['kind']}:{item['index']}" for item in resolved], dropped


def test_validate_all_valid_kinds() -> None:
    resolved, dropped = validate_and_resolve_citations(
        ["news:0", "related_news:0", "precedent:0"], NEWS_ITEMS, RELATED, PRECEDENTS
    )
    assert dropped == []
    assert resolved == [
        {
            "kind": "news",
            "index": 0,
            "source": "BBC Sport",
            "title": "Chelsea striker ruled out",
            "url": "https://example.com/news/1",
            "published_at": "2025-03-15T09:30:00+00:00",
        },
        {
            "kind": "related_news",
            "index": 0,
            "source": "ESPN",
            "title": "Arsenal keeper doubtful",
            "url": "https://example.com/news/50",
            "published_at": "2025-03-14T09:00:00+00:00",
        },
        {
            "kind": "precedent",
            "index": 0,
            "summary": "Sharp move",
            "movement_type": "sharp",
            "league": "EPL",
            "similarity": 0.52,
        },
    ]


@pytest.mark.parametrize(
    "citation",
    [
        "news:99",  # out of bounds
        "news:-1",
        "foo:0",  # unknown kind
        "news",  # malformed
        "",
        "news:",
        "news:one",
        "news:0:1",
        "[news:0]",
        "news: 0",
        "news:²",
        "0",
    ],
)
def test_validate_drops_invalid(citation: str) -> None:
    assert resolve(citation) == ([], [citation])


def test_validate_empty() -> None:
    assert resolve() == ([], [])


def test_validate_dedupes() -> None:
    # A repeated citation is not invalid, so it is not reported as dropped.
    assert resolve("news:0", "news:0") == (["news:0"], [])


def test_validate_ordering_deterministic() -> None:
    expected = ["news:0", "news:1", "related_news:0", "precedent:0"]
    assert resolve("precedent:0", "news:1", "related_news:0", "news:0")[0] == expected


def test_validate_news_item_with_missing_url() -> None:
    resolved, _ = validate_and_resolve_citations(["news:0"], [{"title": "x"}], [], [])
    assert resolved[0]["url"] is None
    assert resolved[0]["source"] == ""


def test_validate_precedent_uses_summary_field() -> None:
    resolved, _ = validate_and_resolve_citations(["precedent:0"], [], [], [{"id": 1}])
    assert resolved[0]["summary"] == ""
