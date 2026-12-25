"""Check that Langfuse can be reached, and send a test trace with a score.

Usage: python -m scripts.langfuse_smoke [--host http://localhost:3000]

Exits 1 if Langfuse is disabled, does not answer or rejects the keys.
"""

import argparse
import os
import sys
from collections.abc import Sequence
from uuid import uuid4

from app.agents.observability import (
    analysis_trace,
    init_langfuse,
    is_enabled,
    score_analysis,
    shutdown_langfuse,
)
from app.core.config import get_settings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Send a test trace to Langfuse.")
    parser.add_argument("--host", help="replaces LANGFUSE_HOST for this check")
    args = parser.parse_args(argv)
    if args.host:
        os.environ["LANGFUSE_HOST"] = args.host
        get_settings.cache_clear()

    if not is_enabled():
        print(
            "Langfuse disabled — set LANGFUSE_PUBLIC_KEY/SECRET_KEY/HOST and LANGFUSE_ENABLED=true",
            file=sys.stderr,
        )
        return 1
    try:
        client = init_langfuse()
        if client is None:
            print("ERROR the Langfuse client could not be created", file=sys.stderr)
            return 1
        # Traces are sent in the background, where a failure is only logged. This one raises.
        if not client.auth_check():
            print("ERROR Langfuse rejected the keys", file=sys.stderr)
            return 1
        analysis_id = str(uuid4())
        with analysis_trace(analysis_id, metadata={"smoke": True}) as trace:
            trace.update(output={"ok": True})
        score_analysis(analysis_id, "smoke", 1.0, comment="smoke test")
    except Exception as error:
        host = get_settings().langfuse_host
        print(f"ERROR no answer from {host}: {type(error).__name__}", file=sys.stderr)
        return 1
    finally:
        # Sends the trace
        shutdown_langfuse()
    print(f"Langfuse smoke OK trace_id={trace.id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
