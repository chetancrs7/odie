"""Runs the agent graph for the API: the only place where a request starts the graph."""

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.exc import SQLAlchemyError

from app.agents.graph import get_graph
from app.agents.nodes._base import describe_error
from app.agents.observability.langfuse_client import is_enabled as langfuse_is_enabled
from app.agents.observability.tracing import (
    analysis_trace,
    build_analysis_metadata,
    create_callback_handler,
)
from app.agents.observability.usage import UsageCollector
from app.agents.state import OdyxState, new_state
from app.api.v1.schemas import AnalyzeRequest
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.context import reset_analysis_id, set_analysis_id
from app.core.guardrails import sanitize_fields, sanitize_report
from app.core.logging import get_logger
from app.db.models import Analysis, BetContext, UserClaim, UserEstimate
from app.db.session import SessionLocal
from app.mcp_server.client import close_mcp_client, init_mcp_client

logger = get_logger(__name__)
# One line per analysis, with its result, latency, tokens and cost
analysis_logger = get_logger("odie.analysis")

# One analysis at a time. The nodes share one MCP client, and parallel runs would soon meet
# the rate limit of the LLM provider. Other requests wait here. More throughput needs a queue
# with workers.
ANALYSIS_LOCK = asyncio.Lock()

NODE_LABELS: dict[str, str] = {
    "load_user_context": "Loading profile",
    "data_hunter": "Fetching odds & news",
    "quant": "Running baseline model",
    "line_analyst": "Analyzing line movement",
    "claim_analyst": "Checking your claim",
    "portfolio_risk": "Assessing your bet",
    "risk_manager": "Stress-testing decision",
    "synthesizer": "Writing report",
    "no_signal": "No signal — short-circuiting",
    "quick_verdict": "Quick verdict",
}

# Texts outside the report that an LLM may have written, and that are saved with it
META_TEXTS = {
    "movement_analysis": ("reasoning",),
    "risk_assessment": ("reasoning", "risk_notes"),
    "claim_analysis": ("remaining_uncertainty",),
}

WORDS_PER_TOKEN_EVENT = 4
# Without a pause, all pieces would arrive at once.
TOKEN_EVENT_PAUSE_SECONDS = 0.02

# The largest number that analyses.ev_pct can hold
MAX_EV_PCT = 9999.99

Emit = Callable[[str, dict[str, Any]], Awaitable[None]]


class AnalysisRunError(Exception):
    """The analysis failed. The message is shown to the user."""


@dataclass
class AnalysisResult:
    analysis_id: str
    share_token: str
    verdict: str
    confidence: float
    ev_pct: float
    report: dict[str, Any]
    trace: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    latency_ms: int = 0

    def to_event(self) -> dict[str, Any]:
        """Return the data of the `final` event, which is also the body of POST /analyze."""
        return {
            "analysis_id": self.analysis_id,
            "share_token": self.share_token,
            "verdict": self.verdict,
            "confidence": self.confidence,
            "ev_pct": self.ev_pct,
            "report": self.report,
            "trace": self.trace,
            "errors": self.errors,
        }


class EventMapper:
    """Turns LangGraph's events into the ones the API sends, and keeps the final state."""

    def __init__(self, analysis_id: str) -> None:
        self.analysis_id = analysis_id
        self.final_state: dict[str, Any] | None = None
        self._started: dict[Any, float] = {}

    def handle(self, ev: Any) -> list[tuple[str, dict[str, Any]]]:
        """Return the events to send for one LangGraph event. Ignores anything unexpected."""
        if not isinstance(ev, dict):
            return []
        kind, name, run_id = ev.get("event"), ev.get("name"), ev.get("run_id")
        data = ev.get("data")
        if not isinstance(data, dict):
            data = {}

        if name in NODE_LABELS:
            if kind == "on_chain_start" and run_id not in self._started:
                self._started[run_id] = time.perf_counter()
                return [("node_started", {"node": name, "label": NODE_LABELS[name]})]
            if kind == "on_chain_end":
                return [("node_completed", self._describe_node(name, run_id, data))]
        elif kind == "on_chain_end" and not ev.get("parent_ids"):
            # Only the graph itself has no parent.
            if isinstance(data.get("output"), dict):
                self.final_state = data["output"]
        return []

    def _describe_node(self, name: str, run_id: Any, data: dict[str, Any]) -> dict[str, Any]:
        started = self._started.get(run_id)
        elapsed_ms = 0 if started is None else int((time.perf_counter() - started) * 1000)
        output = data.get("output")
        trace = output.get("trace") if isinstance(output, dict) else None
        entry: dict[str, Any] = {}
        for item in trace if isinstance(trace, list) else []:
            if isinstance(item, dict) and item.get("node") == name:
                entry = item
        return {
            "node": name,
            "duration_ms": entry.get("duration_ms", elapsed_ms),
            "status": entry.get("status", "error" if data.get("error") else "ok"),
            "summary": entry.get("summary", "done"),
        }


def build_no_signal_report(reason: str) -> dict[str, Any]:
    """Return the report for a run that ended without one."""
    return {
        "verdict": "NO_SIGNAL",
        "confidence": 0.0,
        "ev_pct": 0.0,
        "summary": "Analysis did not complete.",
        "narrative": reason,
        "bull_case": [],
        "bear_case": [],
        "risk_notes": [],
        "citations": [],
    }


def split_narrative(text: str) -> list[str]:
    """Split a text into pieces of a few words. Joined, they are the text again."""
    words = re.findall(r"\s*\S+\s*", text)
    return [
        "".join(words[start : start + WORDS_PER_TOKEN_EVENT])
        for start in range(0, len(words), WORDS_PER_TOKEN_EVENT)
    ]


async def _run_graph(
    state: OdyxState, analysis_id: str, emit: Emit | None, callbacks: list[Any]
) -> dict[str, Any]:
    config = {"callbacks": callbacks}
    if emit is None:
        final_state: dict[str, Any] | None = await get_graph().ainvoke(state, config=config)
    else:
        mapper = EventMapper(analysis_id)
        async for ev in get_graph().astream_events(state, version="v2", config=config):
            for name, data in mapper.handle(ev):
                await emit(name, data)
        final_state = mapper.final_state
    if not final_state:
        raise AnalysisRunError("graph produced no output")
    return final_state


async def _run_with_mcp(
    state: OdyxState,
    analysis_id: str,
    emit: Emit | None,
    errors: list[str],
    callbacks: list[Any],
) -> dict[str, Any]:
    """Run the graph with its own MCP server, which starts and stops in this task."""
    started = False
    if get_settings().mcp_server_enabled:
        try:
            await init_mcp_client()
            started = True
        except Exception as error:
            # The graph then ends in NO_SIGNAL, because it cannot load the match.
            logger.exception("MCP server did not start")
            errors.append(f"mcp init failed: {describe_error(error)}")
    try:
        return await _run_graph(state, analysis_id, emit, callbacks)
    finally:
        if started:
            try:
                await close_mcp_client()
            except Exception:
                logger.warning("MCP server did not stop cleanly", exc_info=True)


def _build_meta(
    final_state: dict[str, Any], flags: list[str], errors: list[str]
) -> tuple[dict[str, Any], list[str]]:
    """Return what is saved behind the report, with filtered texts, and all flags."""
    outputs = {}
    flags = list(flags)
    for name, fields in META_TEXTS.items():
        value = final_state.get(name)
        if isinstance(value, dict):
            value, found = sanitize_fields(value, fields)
            flags += [f"{name}.{flag}" for flag in found]
        outputs[name] = value
    meta = {
        "trace": final_state.get("trace", []),
        "errors": errors,
        "movement": outputs["movement_analysis"],
        "quant_baseline": final_state.get("quant_baseline"),
        "risk_assessment": outputs["risk_assessment"],
        "portfolio_assessment": final_state.get("portfolio_assessment"),
        "claim_analysis": outputs["claim_analysis"],
        "citation_objects": final_state.get("citation_objects", []),
    }
    return meta, flags


def _persist_analysis(
    principal: Principal,
    payload: AnalyzeRequest,
    result: AnalysisResult,
    report_json: dict[str, Any],
    claim_analysis: dict[str, Any],
    token_cost: float,
) -> None:
    """Save the analysis with the user's bet, claim and estimate. Raises AnalysisRunError."""
    analysis_id = UUID(result.analysis_id)
    ev_pct = max(-MAX_EV_PCT, min(MAX_EV_PCT, result.ev_pct))
    try:
        with SessionLocal() as session:
            session.add(
                Analysis(
                    id=analysis_id,
                    user_id=principal.subject,
                    match_id=payload.match_id,
                    market=payload.selection,
                    depth_mode=payload.depth_mode,
                    verdict=result.verdict,
                    confidence=Decimal(str(round(result.confidence, 3))),
                    ev_pct=Decimal(str(round(ev_pct, 2))),
                    report_json=report_json,
                    latency_ms=result.latency_ms,
                    # NULL if nothing was counted. The column keeps 4 decimals; the exact
                    # number is in report_json.meta.usage.
                    token_cost=Decimal(str(round(token_cost, 6))) if token_cost > 0 else None,
                    share_token=result.share_token,
                )
            )
            # The models have no relationships that would tell SQLAlchemy the order.
            session.flush()
            if payload.bet_context:
                bet = payload.bet_context
                session.add(
                    BetContext(
                        analysis_id=analysis_id,
                        selection=payload.selection,
                        user_odds=Decimal(str(bet.user_odds)),
                        stake=None if bet.stake is None else Decimal(str(bet.stake)),
                        bet_type=bet.bet_type,
                        legs=bet.legs,
                    )
                )
            if payload.user_claim:
                status = claim_analysis.get("status")
                priced_in = {
                    "already_priced_in": True,
                    "partially_priced_in": True,
                    "not_priced_in": False,
                }.get(status or "")
                session.add(
                    UserClaim(
                        analysis_id=analysis_id,
                        claim_text=payload.user_claim,
                        priced_in=priced_in,
                        verdict_text=status,
                        evidence=claim_analysis.get("evidence") or None,
                    )
                )
            if payload.user_estimate is not None:
                session.add(
                    UserEstimate(
                        analysis_id=analysis_id,
                        user_id=principal.subject,
                        estimate=Decimal(str(round(payload.user_estimate, 3))),
                    )
                )
            session.commit()
    except SQLAlchemyError as error:
        logger.exception("could not save analysis %s", result.analysis_id)
        # Without the message, which contains the SQL and its values.
        raise AnalysisRunError(f"persistence failed: {type(error).__name__}") from error


async def run_analysis(
    principal: Principal, payload: AnalyzeRequest, emit: Emit | None = None
) -> AnalysisResult:
    """Run the graph, filter and save the report, and return it.

    With `emit`, the progress is reported as events while the graph runs. The caller sends the
    `final` event. Raises AnalysisRunError if there is no output or it cannot be saved.
    """
    analysis_id = str(uuid4())
    # For the logs
    token = set_analysis_id(analysis_id)
    try:
        return await _run_analysis(analysis_id, principal, payload, emit)
    finally:
        reset_analysis_id(token)


async def _run_analysis(
    analysis_id: str, principal: Principal, payload: AnalyzeRequest, emit: Emit | None
) -> AnalysisResult:
    state = new_state(
        match_id=str(payload.match_id),
        selection=payload.selection,
        depth_mode=payload.depth_mode,
        user_id=principal.subject,
        user_claim=payload.user_claim,
        bet_context=(
            {"selection": payload.selection, **payload.bet_context.model_dump()}
            if payload.bet_context
            else None
        ),
    )
    if emit:
        await emit(
            "started",
            {
                "analysis_id": analysis_id,
                "match_id": str(payload.match_id),
                "selection": payload.selection,
                "depth_mode": payload.depth_mode,
            },
        )

    errors: list[str] = []
    usage_collector = UsageCollector()
    async with ANALYSIS_LOCK:
        with analysis_trace(analysis_id, metadata=build_analysis_metadata(state)) as trace:
            # Started here, so that the latency does not include waiting for other analyses.
            started = time.perf_counter()
            # The handler attaches to the active span, so it is created inside the trace.
            callbacks = [create_callback_handler(), usage_collector]
            final_state = await _run_with_mcp(state, analysis_id, emit, errors, callbacks)
            latency_ms = int((time.perf_counter() - started) * 1000)

            errors = [*final_state.get("errors", []), *errors]
            report = final_state.get("final_report")
            if not report:
                report = build_no_signal_report(
                    "Analysis did not complete due to an internal error."
                )
                errors.append("graph produced no report")
            clean_report, flags = sanitize_report(report)
            usage = usage_collector.to_dict()
            trace.update(
                output={name: clean_report[name] for name in ("verdict", "confidence", "ev_pct")},
                # Again, because the league and the appetite are known by now
                metadata={**build_analysis_metadata(final_state), "usage": usage},
            )
    meta, flags = _build_meta(final_state, flags, errors)
    report_json = {
        **clean_report,
        "meta": {
            **meta,
            "depth_mode": payload.depth_mode,
            "guardrail_flags": flags,
            "latency_ms": latency_ms,
            "usage": usage,
            "user_estimate": payload.user_estimate,
            "is_placeholder": False,
        },
    }
    result = AnalysisResult(
        analysis_id=analysis_id,
        share_token=uuid4().hex,
        verdict=clean_report["verdict"],
        confidence=round(float(clean_report["confidence"]), 4),
        ev_pct=round(float(clean_report["ev_pct"]), 2),
        report=clean_report,
        trace=final_state.get("trace", []),
        errors=errors,
        latency_ms=latency_ms,
    )
    await asyncio.to_thread(
        _persist_analysis,
        principal,
        payload,
        result,
        report_json,
        final_state.get("claim_analysis") or {},
        usage["cost_usd_estimate"],
    )
    analysis_logger.info(
        "analysis_id=%s match_id=%s selection=%s depth=%s verdict=%s latency_ms=%d "
        "input_tokens=%d output_tokens=%d cost_usd=%.6f langfuse_trace_id=%s",
        analysis_id,
        payload.match_id,
        payload.selection,
        payload.depth_mode,
        result.verdict,
        latency_ms,
        usage["input_tokens"],
        usage["output_tokens"],
        usage["cost_usd_estimate"],
        trace.id if langfuse_is_enabled() else "disabled",
    )

    if emit:
        # The LLMs answer in one piece, because Groq cannot stream structured answers. Sending
        # the finished text in pieces also means that only filtered text is ever shown.
        for piece in split_narrative(clean_report["narrative"]):
            await emit("token", {"text": piece})
            await asyncio.sleep(TOKEN_EVENT_PAUSE_SECONDS)
    return result
