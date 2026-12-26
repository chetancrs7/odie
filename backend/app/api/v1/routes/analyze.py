"""Start an analysis, and get the result as JSON or as a stream of events.

The checks run in this order, so that a request that cannot run does not use up the quota:
sign-in (401), request body (422), match exists (404), guardrail (400), rate limit (429).
"""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.api.v1.schemas import AnalyzeRequest, AnalyzeResponse
from app.api.v1.sse import format_sse
from app.core.auth import CurrentPrincipal, Principal, client_ip
from app.core.config import get_settings
from app.core.errors import guardrail_blocked, not_found, upstream_error
from app.core.guardrails import check_user_claim_async
from app.core.logging import get_logger
from app.core.rate_limit import enforce_or_raise
from app.db.session import SessionLocal
from app.services import catalog
from app.services.analysis_runner import AnalysisRunError, run_analysis

logger = get_logger(__name__)

router = APIRouter(tags=["analyze"])

STREAM_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    # Keeps nginx from collecting the events before it passes them on.
    "X-Accel-Buffering": "no",
}

# The event loop keeps only weak references to tasks.
_running_tasks: set[asyncio.Task[None]] = set()


def _match_exists(payload: AnalyzeRequest) -> bool:
    # A session of its own: one from Depends(get_db) would stay open during the whole stream.
    with SessionLocal() as session:
        return catalog.match_exists(session, payload.match_id)


def _apply_rate_limit(principal: Principal, payload: AnalyzeRequest, ip: str) -> None:
    settings = get_settings()
    quick = payload.depth_mode == "quick"
    keys = [f"analyze:{principal.subject}:{payload.depth_mode}"]
    if principal.is_guest:
        limit = (
            settings.rate_limit_guest_quick_per_hour
            if quick
            else settings.rate_limit_guest_deep_per_hour
        )
        # Otherwise a new guest token would reset the limit.
        keys.append(f"analyze_ip:{ip}:{payload.depth_mode}")
    else:
        limit = (
            settings.rate_limit_user_quick_per_hour
            if quick
            else settings.rate_limit_user_deep_per_hour
        )
    enforce_or_raise(keys, limit, 3600)


async def _check_request(principal: Principal, payload: AnalyzeRequest, request: Request) -> None:
    """Run the checks after sign-in and validation, and clean up the claim."""
    if not await run_in_threadpool(_match_exists, payload):
        raise not_found("Match not found", code="match_not_found")
    result = await check_user_claim_async(payload.user_claim)
    if not result.allowed:
        raise guardrail_blocked(result.categories)
    payload.user_claim = result.sanitized_text or None
    _apply_rate_limit(principal, payload, client_ip(request))


@router.post("/analyze")
async def analyze(
    payload: AnalyzeRequest, principal: CurrentPrincipal, request: Request
) -> AnalyzeResponse:
    """Run an analysis and return the report. This can take a minute or more."""
    await _check_request(principal, payload, request)
    try:
        result = await run_analysis(principal, payload, emit=None)
    except AnalysisRunError as error:
        raise upstream_error("analysis_failed", str(error)) from error
    return AnalyzeResponse(**result.to_event())


@router.post(
    "/analyze/stream",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "Server-sent events: started, node_started, node_completed, token, "
            "and at the end final or error",
            "content": {"text/event-stream": {"schema": {"type": "string"}}},
        }
    },
)
async def analyze_stream(
    payload: AnalyzeRequest, principal: CurrentPrincipal, request: Request
) -> StreamingResponse:
    """Run an analysis and stream its progress. Closing the connection stops the analysis."""
    await _check_request(principal, payload, request)
    return StreamingResponse(
        _stream_events(principal, payload), media_type="text/event-stream", headers=STREAM_HEADERS
    )


async def _stream_events(principal: Principal, payload: AnalyzeRequest) -> AsyncIterator[str]:
    # None marks the end.
    queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

    async def emit(event: str, data: dict[str, Any]) -> None:
        await queue.put((event, data))

    async def run() -> None:
        try:
            result = await run_analysis(principal, payload, emit=emit)
            await emit("final", result.to_event())
        except AnalysisRunError as error:
            await emit("error", {"message": str(error), "retryable": True})
        except Exception:
            logger.exception("analysis failed")
            await emit("error", {"message": "internal error", "retryable": True})
        finally:
            queue.put_nowait(None)

    # A task of its own, so that heartbeats can be sent while the graph runs.
    task = asyncio.create_task(run())
    _running_tasks.add(task)
    last_event = ""
    task.add_done_callback(_running_tasks.discard)
    try:
        while True:
            try:
                item = await asyncio.wait_for(
                    queue.get(), timeout=get_settings().sse_heartbeat_seconds
                )
            except TimeoutError:
                yield ": heartbeat\n\n"
                continue
            if item is None:
                if last_event not in ("final", "error"):
                    # The run was cancelled from within, for example by a crashed MCP server.
                    yield format_sse("error", {"message": "internal error", "retryable": True})
                break
            last_event = item[0]
            yield format_sse(*item)
    finally:
        # Still running only if the client is gone. The task is not awaited: Starlette cancels
        # this generator repeatedly, and an await would pass that on and interrupt the task
        # while it stops the MCP server and releases the lock.
        task.cancel()
