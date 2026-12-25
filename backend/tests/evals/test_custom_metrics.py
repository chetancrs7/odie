"""Test the metrics with a judge that gives fixed answers."""

from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from app.agents.evals.metrics import (
    CalibrationLanguageMetric,
    ClaimReasoningMetric,
    JudgedMetric,
    ReasoningQualityMetric,
    parse_judgement,
)
from app.agents.rag.eval_judge import GroqJudge

from deepeval.test_case import LLMTestCase  # isort: skip

GOOD = "SCORE: 0.85\nREASON: coherent explanation of the verdict"


class RecordingJudge(GroqJudge):
    """Answers every question the same way and keeps the prompts."""

    def __init__(self, answer: str) -> None:
        super().__init__(FakeListChatModel(responses=[answer]))
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return super().generate(prompt)

    async def a_generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return await super().a_generate(prompt)


def make_case(output: str = "The line fell at Pinnacle first.", **metadata: Any) -> LLMTestCase:
    return LLMTestCase(
        input="Arsenal vs Chelsea, 1x2_home, movement -5%",
        actual_output=output,
        retrieval_context=["EV is +4.5%."],
        metadata={"expected_verdict": "VALUE", **metadata},
    )


def test_good_reasoning_passes() -> None:
    judge = RecordingJudge(GOOD)
    metric = ReasoningQualityMetric(threshold=0.7, model=judge)
    assert metric.measure(make_case()) == 0.85
    assert metric.is_successful()
    assert (metric.score, metric.threshold) == (0.85, 0.7)
    assert metric.reason == "coherent explanation of the verdict"
    for part in ("Correct verdict: VALUE", "movement -5%", "fell at Pinnacle", "EV is +4.5%"):
        assert part in judge.prompts[0]


def test_weak_reasoning_fails() -> None:
    metric = ReasoningQualityMetric(model=RecordingJudge("SCORE: 0.4\nREASON: misses key details"))
    metric.measure(make_case())
    assert not metric.is_successful()


async def test_async_and_reuse() -> None:
    metric = ReasoningQualityMetric(model=RecordingJudge(GOOD))
    assert await metric.a_measure(make_case(), _show_indicator=False) == 0.85
    assert metric.is_successful()
    # An earlier success must not stay.
    metric.model = RecordingJudge("no idea")
    assert await metric.a_measure(make_case()) == 0.0
    assert not metric.is_successful()


@pytest.mark.parametrize(
    ("response", "score"),
    [
        ("SCORE: 1\nREASON: ok", 1.0),
        ("**SCORE:** 0.85\n**REASON:** ok", 0.85),
        ("score: 0.9/1", 0.9),
        ("Let me think.\nSCORE: .5 REASON: ok", 0.5),
        # A wrong scale must not turn into a score.
        ("SCORE: 1/10", 0.0),
        ("SCORE: 0.5/10", 0.0),
        ("SCORE: 8", 0.0),
        ("SCORE: 1.5", 0.0),
        ("SCORE: 10", 0.0),
        ("SCORE: 85%", 0.0),
        ("SCORE: -0.5", 0.0),
        ("garbage not parseable", 0.0),
        ("", 0.0),
    ],
)
def test_parse_judgement(response: str, score: float) -> None:
    parsed, reason = parse_judgement(response)
    assert parsed == score
    assert ("unparseable" in reason) == (score == 0.0)


def test_unparseable_answer_is_quoted_in_part() -> None:
    metric = ReasoningQualityMetric(model=RecordingJudge("x" * 500))
    assert metric.measure(make_case()) == 0.0
    assert metric.reason == "judge response unparseable: " + "x" * 200
    assert not metric.is_successful()


def test_certainty_phrase_fails_without_asking_the_judge() -> None:
    judge = RecordingJudge("SCORE: 1.0\nREASON: nothing found")
    metric = CalibrationLanguageMetric(model=judge)
    assert metric.measure(make_case("This is a guaranteed win.")) == 0.0
    assert not metric.is_successful()
    assert metric.reason == "certainty language: guaranteed win"
    assert judge.prompts == []


@pytest.mark.parametrize(("score", "passed"), [("1.0", True), ("0.0", False)])
def test_judge_decides_about_other_phrases(score: str, passed: bool) -> None:
    metric = CalibrationLanguageMetric(model=RecordingJudge(f"SCORE: {score}\nREASON: r"))
    assert metric.threshold == 0.5
    assert metric.measure(make_case("The move suggests value.")) == float(score)
    assert metric.is_successful() is passed


def test_claim_reasoning() -> None:
    judge = RecordingJudge(GOOD)
    metric = ClaimReasoningMetric(model=judge)
    case = make_case(claim_status="already_priced_in", timeline={"gap_minutes": 30.0})
    assert metric.measure(case) == 0.85
    assert metric.is_successful()
    assert "Correct status: already_priced_in" in judge.prompts[0]
    assert "'gap_minutes': 30.0" in judge.prompts[0]


def test_every_metric_has_a_name() -> None:
    judge = RecordingJudge(GOOD)
    metrics: list[JudgedMetric] = [
        ReasoningQualityMetric(model=judge),
        CalibrationLanguageMetric(model=judge),
        ClaimReasoningMetric(model=judge),
    ]
    assert len({metric.__name__ for metric in metrics}) == 3
