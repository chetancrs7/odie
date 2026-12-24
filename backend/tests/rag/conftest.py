"""Fixtures for the retrieval tests."""

import pytest

from app.agents import llm
from app.agents.state import OdyxState, new_state
from tests.agents.conftest import mcp_client, mcp_client_factory
from tests.agents.fake_llm import FakeStructuredLLM
from tests.agents.samples import MATCH_ID, make_data

__all__ = ["mcp_client", "mcp_client_factory"]


@pytest.fixture
def state() -> OdyxState:
    """The state that line_analyst gets, with a small movement."""
    state = new_state(MATCH_ID, "1x2_home")
    state.update(make_data([1.9, 1.85]))  # type: ignore[typeddict-item]
    state["quant_baseline"] = {"favorite": "home", "home_prob": 0.52, "selection_prob": 0.52}
    return state


@pytest.fixture
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> FakeStructuredLLM:
    model = FakeStructuredLLM()
    monkeypatch.setattr(llm, "get_deep_llm", lambda: model)
    return model
