"""What a reader with a share link may see of a saved report. The stored report stays as it is."""

import re
from typing import Any

# A list of what to show, so that a new field stays private until it is added here.
PUBLIC_ASSESSMENT_FIELDS = (
    "status",
    "selection",
    "user_odds",
    "best_odds",
    "value_lost_pct",
    "ev_pct",
    "ev_best_pct",
    "bet_type",
    "legs_count",
    "appetite",
    "correlation_flags",
    "mutually_exclusive",
)
REPORT_TEXTS = ("summary", "narrative", "bull_case", "bear_case", "risk_notes")

_PRIVATE = re.compile(
    r"\b(stak(e|es|ed|ing)|bankrolls?|kelly|wager\w*|(over[-_ ]?)?expos(ure|ed)|bet[- ]siz\w+)\b",
    re.IGNORECASE,
)
# A capital letter has to follow, so that "approx. 2%" stays in one piece.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[\"'“*_]*[A-Z])")


def _public_text(text: str) -> str:
    """Remove the sentences about the stake or the bankroll."""
    lines = []
    for line in text.split("\n"):
        if _PRIVATE.search(line):
            sentences = _SENTENCE_BREAK.split(line)
            line = " ".join(s for s in sentences if not _PRIVATE.search(s))
        lines.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _public_value(value: Any) -> Any:
    """Clean a text or a list of texts. Texts with nothing left are dropped from a list."""
    if isinstance(value, str):
        return _public_text(value)
    if isinstance(value, list):
        cleaned = [_public_value(item) for item in value]
        return [item for item in cleaned if item != ""]
    return value


def _public_trace(entry: Any) -> Any:
    if not isinstance(entry, dict) or entry.get("node") != "portfolio_risk":
        return entry
    parts = str(entry.get("summary", "")).split()
    return {**entry, "summary": " ".join(p for p in parts if not p.startswith("over_exposure="))}


def public_report(report: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of the report without the stake and bankroll of its owner.

    The writer sees the assessment of the bet, so the report's own texts can repeat them.
    Without an assessment there is nothing to hide, and the report is returned unchanged.
    """
    meta = report.get("meta") or {}
    assessment = meta.get("portfolio_assessment")
    if not assessment:
        return report

    public = {name: assessment[name] for name in PUBLIC_ASSESSMENT_FIELDS if name in assessment}
    for name in ("notes", "summary"):
        if name in assessment:
            public[name] = _public_value(assessment[name])
    texts = {name: _public_value(report[name]) for name in REPORT_TEXTS if name in report}
    trace = [_public_trace(entry) for entry in meta.get("trace") or []]
    return {**report, **texts, "meta": {**meta, "trace": trace, "portfolio_assessment": public}}
