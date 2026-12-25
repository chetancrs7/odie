"""Puts an analysis into one Langfuse trace.

The trace holds a root span, which `analysis_trace` opens. Langfuse's LangChain callback finds it
as the active span and adds one span per graph node and one generation per LLM call below it.
`mcp_span` adds the tool calls. For this to work, the graph must run inside `analysis_trace`, in
the same task.

Nothing here raises because of Langfuse. If it is disabled, everything does nothing.
"""

import logging
import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from langchain_core.callbacks import BaseCallbackHandler

from app.agents.observability.langfuse_client import get_langfuse
from app.core.config import get_settings
from app.core.guest_tokens import SUBJECT_PREFIX

logger = logging.getLogger(__name__)

TRACE_NAME = "odie.analysis"

# Tool calls outside of an analysis, for example from the evals, get no trace of their own.
_in_trace: ContextVar[bool] = ContextVar("in_trace", default=False)


def trace_id_for(analysis_id: str) -> str:
    """Return the trace ID of an analysis: its UUID without dashes, as OpenTelemetry requires."""
    return UUID(analysis_id).hex


class SpanHandle:
    """A span whose failures are ignored. Without a span, it does nothing."""

    def __init__(self, span: Any = None, trace_id: str = "") -> None:
        self._span = span
        self.id = trace_id

    def update(self, **fields: Any) -> None:
        """Set fields of the span, such as output, metadata, level or status_message."""
        if self._span is None:
            return
        try:
            self._span.update(**fields)
        except Exception:
            logger.debug("Langfuse span update failed", exc_info=True)


@contextmanager
def _span(trace_id: str = "", **options: Any) -> Iterator[SpanHandle]:
    """Open a span below the active one. Errors of the body are recorded and raised again."""
    client = get_langfuse()
    manager = span = None
    if client is not None:
        try:
            manager = client.start_as_current_observation(**options)
            span = manager.__enter__()
        except Exception:
            logger.debug("Langfuse span could not be opened", exc_info=True)
            manager = None
    try:
        yield SpanHandle(span, trace_id)
    finally:
        if manager is not None:
            # Not a `with` block, which would mix up errors of Langfuse and of the body.
            body_error = sys.exc_info()
            try:
                manager.__exit__(*body_error)
            except Exception:
                logger.debug("Langfuse span could not be closed", exc_info=True)


@contextmanager
def analysis_trace(
    analysis_id: str, *, metadata: dict[str, Any] | None = None
) -> Iterator[SpanHandle]:
    """Open the trace of an analysis. The handle's `id` is the trace ID."""
    trace_id = trace_id_for(analysis_id)
    token = _in_trace.set(True)
    try:
        with _span(
            trace_id,
            name=TRACE_NAME,
            trace_context={"trace_id": trace_id},
            metadata={"analysis_id": analysis_id, **(metadata or {})},
        ) as handle:
            yield handle
    finally:
        _in_trace.reset(token)


@contextmanager
def mcp_span(tool_name: str, input_data: dict[str, Any] | None = None) -> Iterator[SpanHandle]:
    """Open a span for one MCP tool call. Does nothing outside of an analysis."""
    if not _in_trace.get():
        yield SpanHandle()
        return
    with _span(name=f"mcp.{tool_name}", as_type="tool", input=input_data or {}) as handle:
        yield handle


class NoopCallbackHandler(BaseCallbackHandler):
    """Stands in for Langfuse's handler, so that callers need no special case."""


def create_callback_handler() -> BaseCallbackHandler:
    """Return a LangChain callback that traces nodes and LLM calls. Use a new one per run."""
    if get_langfuse() is None:
        return NoopCallbackHandler()
    try:
        from langfuse.langchain import CallbackHandler

        handler: BaseCallbackHandler = CallbackHandler(
            public_key=get_settings().langfuse_public_key
        )
        # LangChain would call it in another thread, where it cannot make a node's span the
        # active one. The tool calls would then end up next to their node instead of below it.
        handler.run_inline = True
        return handler
    except Exception:
        logger.debug("Langfuse callback could not be created", exc_info=True)
        return NoopCallbackHandler()


def build_analysis_metadata(state: Mapping[str, Any]) -> dict[str, Any]:
    """Describe an analysis without personal data.

    The league and the appetite are only known once the graph has loaded them.
    """
    user_id = state.get("user_id") or ""
    return {
        "match_id": state.get("match_id"),
        "selection": state.get("selection"),
        "depth_mode": state.get("depth_mode"),
        "league": (state.get("match_info") or {}).get("league"),
        "has_bet_context": bool(state.get("bet_context")),
        "has_claim": bool(state.get("user_claim")),
        "appetite": (state.get("user_profile") or {}).get("risk_appetite") or "balanced",
        "user_id_present": bool(user_id),
        "is_guest": user_id.startswith(SUBJECT_PREFIX),
    }


def score_analysis(
    analysis_id: str,
    name: str,
    value: float | None,
    comment: str | None = None,
    *,
    source: str = "",
) -> None:
    """Add a score to the trace of an analysis. Does nothing without a value.

    A second score with the same name and source replaces the first one.
    """
    if value is None:
        return
    client = get_langfuse()
    if client is None:
        return
    try:
        client.create_score(
            trace_id=trace_id_for(analysis_id),
            name=name,
            value=float(value),
            data_type="NUMERIC",
            comment=comment,
            score_id=str(uuid5(NAMESPACE_URL, f"odie:{analysis_id}:{source}:{name}")),
        )
    except Exception:
        logger.debug("Langfuse score failed", exc_info=True)
