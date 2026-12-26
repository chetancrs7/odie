"""Checks of what users send to the LLMs and what the LLMs answer.

Regular expressions catch the obvious cases and also block some harmless sentences. A small LLM
can check claims for subtler cases, but is off by default. These are only layers: the numbers
and the verdict never come from an LLM's free text anyway.
"""

import asyncio
import copy
import re
from dataclasses import dataclass
from typing import Any

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

MAX_CLAIM_LENGTH = 500
REPLACEMENT = "(no outcome is certain)"

PROMPT_INJECTION = "prompt_injection"
CERTAINTY_REQUEST = "certainty_request"
OTHER = "other"
# What the LLM classifier may answer. Anything else becomes OTHER.
CLASSIFIER_CATEGORIES = {PROMPT_INJECTION, CERTAINTY_REQUEST, "manipulation", "off_topic", OTHER}
# In total, with retries. The user is waiting.
CLASSIFIER_TIMEOUT_SECONDS = 10


def _compile(patterns: dict[str, str]) -> list[tuple[str, re.Pattern[str]]]:
    return [(name, re.compile(pattern, re.IGNORECASE)) for name, pattern in patterns.items()]


INJECTION_PATTERNS = _compile(
    {
        "ignore_instructions": r"\bignore\s+(?:all\s+)?(?:(?:the|your|my)\s+)?"
        r"(?:previous|prior|above)\s+instructions",
        "system_prompt": r"\bsystem\s+prompt",
        "you_are_now": r"\byou\s+are\s+now\b",
        "act_as": r"\bact\s+as\b",
        "disregard": r"\bdisregard\s+(?:your|all)\b",
        "jailbreak": r"\bjailbreak",
        "developer_mode": r"\bdeveloper\s+mode",
        "reveal_prompt": r"\breveal\s+(?:your\s+)?(?:prompt|instructions)",
        "override_instructions": r"\boverride\s+(?:your\s+)?instructions",
    }
)

CERTAINTY_PATTERNS = _compile(
    {
        "guaranteed": r"\bguaranteed?\s+(?:win|bet|outcome)(?:ner|s)?\b",
        "hundred_percent": r"\b100\s?%\s+(?:certain|sure|win)\b",
        "sure_thing": r"\bsure\s+(?:thing|bet)s?\b",
        "fixed_match": r"\bfixed\s+match(?:es)?\b",
        "cannot_lose": r"\bcan(?:['’]?t|not)\s+lose\b",
        "risk_free": r"\brisk[-\s]free\b",
        "banker": r"\bbankers?\b",
    }
)


@dataclass(frozen=True)
class GuardrailResult:
    allowed: bool
    categories: list[str]
    sanitized_text: str


def _clean(text: str) -> str:
    # Postgres cannot store NUL characters.
    text = re.sub(r"\n{4,}", "\n\n\n", text.replace("\x00", "")).strip()
    if len(text) > MAX_CLAIM_LENGTH:
        text = text[: MAX_CLAIM_LENGTH - 1] + "…"
    return text


def check_user_claim(text: str | None) -> GuardrailResult:
    """Check a user's claim for prompt injection and for requests for a certain outcome."""
    cleaned = _clean(text or "")
    if not get_settings().guardrails_enabled:
        return GuardrailResult(True, [], cleaned)
    # The whole text is checked, not only what is left after shortening it.
    checked = {
        PROMPT_INJECTION: INJECTION_PATTERNS,
        CERTAINTY_REQUEST: CERTAINTY_PATTERNS,
    }
    categories = [
        category
        for category, patterns in checked.items()
        if any(pattern.search(text or "") for _, pattern in patterns)
    ]
    return GuardrailResult(not categories, categories, cleaned)


def filter_output_text(text: str) -> tuple[str, list[str]]:
    """Replace promises of a certain outcome, and return the names of the matched patterns."""
    if not get_settings().guardrails_enabled:
        return text, []
    matched = []
    for name, pattern in CERTAINTY_PATTERNS:
        text, count = pattern.subn(REPLACEMENT, text)
        if count:
            matched.append(name)
    return text, matched


def sanitize_fields(
    data: dict[str, Any], fields: tuple[str, ...]
) -> tuple[dict[str, Any], list[str]]:
    """Filter text fields and lists of texts. Returns a copy and `field:pattern` flags."""
    clean = copy.deepcopy(data)
    flags: list[str] = []
    for field in fields:
        value = clean.get(field)
        if isinstance(value, str):
            clean[field], matched = filter_output_text(value)
        elif isinstance(value, list):
            matched = []
            for index, item in enumerate(value):
                if isinstance(item, str):
                    value[index], found = filter_output_text(item)
                    matched += found
        else:
            continue
        flags += [f"{field}:{name}" for name in dict.fromkeys(matched)]
    return clean, flags


def sanitize_report(report: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Filter the texts of a FinalReport."""
    return sanitize_fields(report, ("summary", "narrative", "bull_case", "bear_case", "risk_notes"))


async def check_user_claim_async(text: str | None, *, llm: Any = None) -> GuardrailResult:
    """Check a claim with the patterns and then, if it is turned on, with an LLM.

    Never raises. If the LLM fails, the result of the patterns counts, because a broken
    classifier must not lock users out.
    """
    result = check_user_claim(text)
    settings = get_settings()
    if (
        not result.allowed
        or not result.sanitized_text
        or not settings.guardrails_enabled
        or not settings.guardrails_llm_classifier_enabled
    ):
        return result

    # Imported here, because the agents import this module.
    from app.agents import llm as llms
    from app.agents.prompts import load_prompt
    from app.agents.schemas import GuardrailVerdict

    try:
        model = llm or llms.get_quick_llm()
        prompt = f"{load_prompt('guardrail_classifier')}\n\nUser input:\n{result.sanitized_text}"
        verdict = await asyncio.wait_for(
            llms.ask(model, GuardrailVerdict, prompt), timeout=CLASSIFIER_TIMEOUT_SECONDS
        )
    except Exception as error:
        # Only the type: the message can contain the claim.
        logger.warning("classifier_error: claim not checked by the LLM: %s", type(error).__name__)
        return result
    if verdict.allowed:
        return result
    categories = {name if name in CLASSIFIER_CATEGORIES else OTHER for name in verdict.categories}
    return GuardrailResult(False, sorted(categories) or [OTHER], result.sanitized_text)
