from typing import Any

import pytest

from app.agents.observability import analysis_trace
from app.mcp_server.client import OdyxMCPClient
from tests.observability.conftest import FakeLangfuse
from tests.observability.test_tracing_enabled import ANALYSIS_ID


class Client(OdyxMCPClient):
    """Answers without a server."""

    def __init__(self, answer: Any) -> None:
        super().__init__()
        self.answer = answer

    async def _call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


async def test_span_has_the_arguments_but_not_the_result(fake_langfuse: FakeLangfuse) -> None:
    with analysis_trace(ANALYSIS_ID):
        result = await Client({"home": "Arsenal"}).call_tool("get_match_info", match_id="m1")
    assert result == {"home": "Arsenal"}
    span = fake_langfuse.spans[1]
    assert (span.options["name"], span.options["as_type"]) == ("mcp.get_match_info", "tool")
    assert span.options["input"] == {"args": {"match_id": "m1"}}
    assert span.updates == [{"output": {"ok": True, "n_chars": 19}}]


async def test_failed_call(fake_langfuse: FakeLangfuse) -> None:
    with pytest.raises(RuntimeError, match="no such match"), analysis_trace(ANALYSIS_ID):
        await Client(RuntimeError("no such match")).call_tool("get_match_info", match_id="m1")
    assert fake_langfuse.spans[1].updates == [{"level": "ERROR", "status_message": "no such match"}]
    assert fake_langfuse.spans[1].closed


async def test_works_without_langfuse() -> None:
    assert await Client([1]).call_tool("get_match_info", match_id="m1") == [1]
