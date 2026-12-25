import asyncio
import contextvars

from app.core import context


def test_set_and_reset() -> None:
    assert (context.get_request_id(), context.get_analysis_id()) == (None, None)
    request, analysis = context.set_request_id("r1"), context.set_analysis_id("a1")
    assert (context.get_request_id(), context.get_analysis_id()) == ("r1", "a1")
    context.reset_analysis_id(analysis)
    context.reset_request_id(request)
    assert (context.get_request_id(), context.get_analysis_id()) == (None, None)


def test_reset_context() -> None:
    context.set_request_id("r1")
    context.set_analysis_id("a1")
    context.reset_context()
    assert (context.get_request_id(), context.get_analysis_id()) == (None, None)


def test_token_from_another_context_is_ignored() -> None:
    token = contextvars.copy_context().run(context.set_request_id, "other")
    context.reset_request_id(token)
    assert context.get_request_id() is None


async def test_tasks_do_not_mix() -> None:
    async def work(value: str) -> tuple[str | None, str | None]:
        context.set_analysis_id(value)
        await asyncio.sleep(0)
        # Threads get a copy as well. Results are saved in one.
        return context.get_analysis_id(), await asyncio.to_thread(context.get_analysis_id)

    assert await asyncio.gather(work("a"), work("b")) == [("a", "a"), ("b", "b")]
    assert context.get_analysis_id() is None
