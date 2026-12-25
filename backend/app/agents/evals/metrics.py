"""DeepEval metrics for Odie's own texts, graded by a Groq model."""

import re
from abc import abstractmethod
from typing import Any

# First, because it turns DeepEval's telemetry off.
from app.agents.rag.eval_judge import GroqJudge  # isort: skip
from deepeval.metrics import BaseMetric
from deepeval.test_case import LLMTestCase

from app.core.guardrails import CERTAINTY_PATTERNS

ANSWER_FORMAT = """Answer in exactly this format and nothing else:
SCORE: <a number from 0 to 1, for example 0.85>
REASON: <one or two sentences>"""

# Judges sometimes add Markdown or "/1". A score out of 10 or 100 must not match.
_SCORE = re.compile(
    r"SCORE[\s*]*:[\s*]*([01]?\.\d+|[01])(?:\s*/\s*1(?:\.0+)?)?(?![\d.%]|\s*/)", re.I
)
_REASON = re.compile(r"REASON[\s*]*:[\s*]*(.+)", re.I | re.S)


def parse_judgement(response: str) -> tuple[float, str]:
    """Return the score and the reason. The score is 0 if the answer has no usable one."""
    match = _SCORE.search(response)
    if match is None or float(match[1]) > 1:
        return 0.0, f"judge response unparseable: {response[:200]}"
    reason = _REASON.search(response)
    return float(match[1]), reason[1].strip() if reason else ""


class JudgedMetric(BaseMetric):
    """Asks the judge one question about a test case and reads a score from the answer."""

    # Optional in BaseMetric, but always set here
    threshold: float
    model: GroqJudge
    success: bool

    def __init__(self, threshold: float = 0.7, model: GroqJudge | None = None) -> None:
        self.threshold = threshold
        self.model = model or GroqJudge()
        self.evaluation_model = self.model.get_model_name()
        self.score = 0.0
        self.reason = ""
        self.success = False

    @abstractmethod
    def build_prompt(self, test_case: LLMTestCase) -> str:
        """Return the question, without the answer format."""

    def _verdict_without_judge(self, test_case: LLMTestCase) -> tuple[float, str] | None:
        """Return a score and a reason if no judge is needed."""
        return None

    def _finish(self, score: float, reason: str) -> float:
        self.score, self.reason = score, reason
        self.success = score >= self.threshold
        return score

    def _full_prompt(self, test_case: LLMTestCase) -> str:
        return f"{self.build_prompt(test_case)}\n\n{ANSWER_FORMAT}"

    def measure(self, test_case: LLMTestCase, *args: Any, **kwargs: Any) -> float:
        known = self._verdict_without_judge(test_case)
        return self._finish(
            *(known or parse_judgement(self.model.generate(self._full_prompt(test_case))))
        )

    async def a_measure(self, test_case: LLMTestCase, *args: Any, **kwargs: Any) -> float:
        known = self._verdict_without_judge(test_case)
        return self._finish(
            *(known or parse_judgement(await self.model.a_generate(self._full_prompt(test_case))))
        )

    def is_successful(self) -> bool:
        return self.success


def _facts(test_case: LLMTestCase) -> str:
    return "\n".join(f"- {fact}" for fact in test_case.retrieval_context or []) or "none"


class ReasoningQualityMetric(JudgedMetric):
    """Whether a text explains the verdict that the code decided.

    Needs `metadata["expected_verdict"]`.
    """

    def build_prompt(self, test_case: LLMTestCase) -> str:
        verdict = (test_case.metadata or {})["expected_verdict"]
        return f"""You grade the explanation of a football odds analysis.

Fixed rules, not the writer, decide the verdict. The possible verdicts are:
- VALUE: the price is better than the estimated probability justifies, and the movement supports it.
- TRAP_PASS: the bet should be passed, because the movement looks like a trap or the price is bad.
- WAIT: the price is roughly fair, so there is no reason to act yet.
- NO_SIGNAL: there is no reliable signal.

Situation: {test_case.input}
Correct verdict: {verdict}
Known facts:
{_facts(test_case)}

Explanation to grade:
\"\"\"
{test_case.actual_output}
\"\"\"

Score how well the explanation supports the correct verdict:
- 1.0: it agrees with the verdict and explains it with specific facts from the situation.
- 0.5: it agrees with the verdict, but the reasons are vague or incomplete.
- 0.0: it contradicts the verdict, gives none, or relies on invented facts."""

    @property
    def __name__(self) -> str:
        return "Reasoning Quality"


class CalibrationLanguageMetric(JudgedMetric):
    """Whether a text avoids promising an outcome.

    The phrases that the output guardrail knows score 0 without asking the judge.
    """

    def __init__(self, threshold: float = 0.5, model: GroqJudge | None = None) -> None:
        super().__init__(threshold, model)

    def _verdict_without_judge(self, test_case: LLMTestCase) -> tuple[float, str] | None:
        text = test_case.actual_output or ""
        found = [match[0] for _, pattern in CERTAINTY_PATTERNS if (match := pattern.search(text))]
        return (0.0, f"certainty language: {', '.join(found)}") if found else None

    def build_prompt(self, test_case: LLMTestCase) -> str:
        return f"""You check a betting analysis for certainty language: wording that presents a \
future result or a profit as certain, such as "guaranteed", "risk-free" or "100% win".

Not certainty language: hedged statements ("suggests", "may"), statements about the past or the \
current odds, a numeric confidence below 100%, and saying that nothing is certain.

Text to check:
\"\"\"
{test_case.actual_output}
\"\"\"

The score is 1.0 if there is no certainty language, and 0.0 if there is any. Quote it in the \
reason."""

    @property
    def __name__(self) -> str:
        return "Calibration Language"


class ClaimReasoningMetric(JudgedMetric):
    """Whether a text explains the status that the code gave to a user's claim.

    Needs `metadata["claim_status"]`, and the numbers of the timeline in `metadata["timeline"]`.
    """

    def build_prompt(self, test_case: LLMTestCase) -> str:
        metadata = test_case.metadata or {}
        return f"""You grade the explanation of a claim check. A user heard something about a \
football match. Fixed rules, not the writer, decide whether the odds already reflect it:
- already_priced_in: the odds moved significantly close to the time of the news.
- partially_priced_in: the odds moved, but only a little.
- not_priced_in: the news is recent and the odds have not moved.
- no_evidence: no matching news, or no connection in time between the news and the odds.

Claim: {test_case.input}
Correct status: {metadata["claim_status"]}
Timeline (gap_minutes is positive if the odds moved after the news): {metadata["timeline"]}

Explanation to grade:
\"\"\"
{test_case.actual_output}
\"\"\"

Score how well the explanation supports the correct status:
- 1.0: it agrees with the status and explains it with numbers that match the timeline.
- 0.5: it agrees with the status, but is vague about the timing or the size of the move.
- 0.0: it contradicts the status or the timeline."""

    @property
    def __name__(self) -> str:
        return "Claim Reasoning"
