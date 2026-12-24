"""Server-sent events."""

import json
from typing import Any


def format_sse(event: str, data: dict[str, Any]) -> str:
    """Return one event. JSON escapes line breaks, so the data always fits on one line."""
    return f"event: {event}\ndata: {json.dumps(data, default=str, ensure_ascii=False)}\n\n"
