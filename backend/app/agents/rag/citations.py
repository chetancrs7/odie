"""Turn citation strings from the LLM into the items they point to."""

from collections.abc import Mapping, Sequence
from typing import Any

NEWS_KINDS = ("news", "related_news")


def _resolve(kind: str, index: int, item: Mapping[str, Any]) -> dict[str, Any]:
    if kind in NEWS_KINDS:
        return {
            "kind": kind,
            "index": index,
            "source": item.get("source", ""),
            "title": item.get("title", ""),
            "url": item.get("url"),
            "published_at": item.get("published_at_iso"),
        }
    return {
        "kind": kind,
        "index": index,
        "summary": item.get("summary", ""),
        "movement_type": item.get("movement_type", ""),
        "league": item.get("league"),
        "similarity": item.get("similarity", 0.0),
    }


def validate_and_resolve_citations(
    verdict_citations: Sequence[str],
    news_items: Sequence[Mapping[str, Any]],
    related_news: Sequence[Mapping[str, Any]],
    precedents: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Resolve strings like `news:1` or `precedent:0`. Returns (resolved, dropped).

    Anything that does not exactly match `kind:index`, or points to no item, is dropped.
    A repeated citation is not invalid, so it is left out of both lists. The result is
    sorted by kind (news, related_news, precedent) and index.
    """
    sources = {"news": news_items, "related_news": related_news, "precedent": precedents}
    found: set[tuple[str, int]] = set()
    dropped = []
    for citation in verdict_citations:
        kind, _, number = citation.partition(":")
        is_index = number.isascii() and number.isdigit()
        if kind in sources and is_index and int(number) < len(sources[kind]):
            found.add((kind, int(number)))
        else:
            dropped.append(citation)
    order = list(sources)
    resolved = [
        _resolve(kind, index, sources[kind][index])
        for kind, index in sorted(found, key=lambda key: (order.index(key[0]), key[1]))
    ]
    return resolved, dropped
