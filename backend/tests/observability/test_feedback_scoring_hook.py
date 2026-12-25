from uuid import UUID

import pytest

from app.api.v1.schemas import FeedbackIn
from app.services.feedback_service import _emit_langfuse_scores
from tests.observability.conftest import FakeLangfuse
from tests.observability.test_tracing_enabled import ANALYSIS_ID, TRACE_ID


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"useful": True, "verdict_right": False}, [("useful", 1.0), ("verdict_right", 0.0)]),
        ({"useful": False}, [("useful", 0.0)]),
        ({"verdict_right": True}, [("verdict_right", 1.0)]),
    ],
)
def test_answers_become_scores(
    fake_langfuse: FakeLangfuse, fields: dict[str, bool], expected: list[tuple[str, float]]
) -> None:
    _emit_langfuse_scores("secret-user", UUID(ANALYSIS_ID), FeedbackIn.model_validate(fields))
    assert [(score["name"], score["value"]) for score in fake_langfuse.scores] == expected
    assert {score["trace_id"] for score in fake_langfuse.scores} == {TRACE_ID}
    assert "secret-user" not in str(fake_langfuse.scores)


def test_broken_or_disabled_langfuse_is_ignored(fake_langfuse: FakeLangfuse) -> None:
    fake_langfuse.broken = True
    _emit_langfuse_scores("u", UUID(ANALYSIS_ID), FeedbackIn(useful=True))
