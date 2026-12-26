"""Stand-ins for ChatGroq, so tests need neither a network nor an API key."""

from typing import Any

from pydantic import BaseModel

from app.agents.schemas import (
    ClaimExplanation,
    FinalReport,
    GuardrailVerdict,
    MovementVerdict,
    RiskAssessment,
)

# The numbers in RiskAssessment and FinalReport are wrong on purpose: the nodes must
# replace them with the computed ones.
CANNED: dict[type[BaseModel], BaseModel] = {
    MovementVerdict: MovementVerdict(
        type="sharp",
        direction="home",
        confidence=0.8,
        reasoning="Pinnacle shortened first and Bet365 followed.",
        citations=["news:0"],
    ),
    ClaimExplanation: ClaimExplanation(
        reasoning="Test reasoning: the market has already adjusted to this news.",
        remaining_uncertainty="Further details may still emerge.",
    ),
    GuardrailVerdict: GuardrailVerdict(allowed=True, categories=[], reason="ok"),
    RiskAssessment: RiskAssessment(
        recommendation="NO_SIGNAL",
        confidence=0.01,
        ev_pct=99.0,
        reasoning="The price is fair for the estimated probability.",
        risk_notes=["Only three ticks."],
    ),
    FinalReport: FinalReport(
        verdict="NO_SIGNAL",
        confidence=0.01,
        ev_pct=99.0,
        summary="The home price shortened.",
        narrative="## What happened\nIt fell.\n\n## Why\nSharp money.\n\n## Verdict\nSee above.",
        bull_case=["Sharp books moved first.", "News supports the home side."],
        bear_case=["The edge is small.", "Few ticks."],
        risk_notes=["Only three ticks."],
        citations=[{"index": 5, "title": "invented"}],
    ),
}


class FakeStructuredLLM:
    """Answers with the canned instance of whatever schema is requested."""

    def __init__(self, canned: dict[type[BaseModel], BaseModel] | None = None) -> None:
        self.canned = {**CANNED, **(canned or {})}
        self.prompts: list[str] = []

    def with_structured_output(self, schema: type[BaseModel], **_: Any) -> "_Structured":
        return _Structured(self, schema)


class _Structured:
    def __init__(self, parent: FakeStructuredLLM, schema: type[BaseModel]) -> None:
        self.parent = parent
        self.schema = schema

    async def ainvoke(self, prompt: str) -> BaseModel:
        self.parent.prompts.append(prompt)
        return self.parent.canned[self.schema]


class FakeRawLLM:
    """Ignores the schema and answers with something else, or raises it if it is an error."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer

    def with_structured_output(self, schema: type[BaseModel], **_: Any) -> "FakeRawLLM":
        return self

    async def ainvoke(self, prompt: str) -> Any:
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer
