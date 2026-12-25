"""Run the agent graph on one match from the terminal.

Usage: python -m scripts.run_graph --list-matches
       python -m scripts.run_graph --match-id UUID --selection 1x2_home [--depth quick]
           [--user-id ID] [--claim TEXT] [--bet-odds 1.9 [--bet-stake 10]] [--json] [--stream]
           [--mcp-timeout SECONDS] [--no-mcp] [--langfuse | --no-langfuse]

Exits 1 if any node reported an error, even when there still is a report.
"""

import argparse
import asyncio
import io
import json
import sys
from collections.abc import Sequence
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.agents import graph
from app.agents.observability import (
    UsageCollector,
    analysis_trace,
    build_analysis_metadata,
    create_callback_handler,
    is_enabled,
    shutdown_langfuse,
)
from app.agents.state import SELECTIONS, OdyxState, new_state
from app.core.config import get_settings
from app.db.models import Match
from app.db.session import SessionFactory
from app.mcp_server import client as mcp_client

LIST_LIMIT = 10
JSON_KEYS = (
    "final_report",
    "movement_analysis",
    "citation_objects",
    "claim_analysis",
    "portfolio_assessment",
    "trace",
    "errors",
)


def list_matches() -> int:
    """Print the first matches by kickoff, one per line with the ID first."""
    try:
        with SessionFactory() as session:
            matches = session.scalars(
                select(Match).order_by(Match.kickoff_utc, Match.id).limit(LIST_LIMIT)
            ).all()
    except SQLAlchemyError as error:
        print(f"Could not read matches ({type(error).__name__}).", file=sys.stderr)
        print("Is Postgres running, and has `make db-migrate` been run?", file=sys.stderr)
        return 1
    if not matches:
        print("There are no matches. Run `make db-seed-fast` first.", file=sys.stderr)
        return 1
    for match in matches:
        kickoff = f"{match.kickoff_utc:%Y-%m-%d %H:%M} UTC"
        print(f"{match.id} | {match.league} | {match.home_team} vs {match.away_team} | {kickoff}")
    return 0


def format_trace(entry: dict[str, Any]) -> str:
    """Format one trace entry as a table row."""
    return (
        f"{entry['node']:<18} {entry['duration_ms']:>7} ms  {entry['status']:<7} {entry['summary']}"
    )


async def stream_graph(state: OdyxState, out: Any, callbacks: list[Any]) -> OdyxState:
    """Run the graph and print each trace entry as soon as its node finishes."""
    final = state
    async for mode, chunk in graph.get_graph().astream(
        state, config={"callbacks": callbacks}, stream_mode=["updates", "values"]
    ):
        if mode == "values":
            final = chunk
            continue
        for update in chunk.values():
            print(format_trace(update["trace"][-1]), file=out, flush=True)
    return final


async def _run(
    state: OdyxState, args: argparse.Namespace, trace_out: Any, callbacks: list[Any]
) -> OdyxState:
    """Run the graph with the MCP server around it, and print the trace."""
    use_mcp = get_settings().mcp_server_enabled and not args.no_mcp
    try:
        if use_mcp:
            try:
                await mcp_client.init_mcp_client(timeout_seconds=args.mcp_timeout)
            except Exception as error:
                # Go on without it: the nodes report the missing client, as with --no-mcp.
                reason = f"{type(error).__name__}: {error}"
                print(f"The MCP server did not start ({reason}).", file=sys.stderr)
        if args.stream:
            return await stream_graph(state, trace_out, callbacks)
        final = await graph.run_graph(state, callbacks=callbacks)
        for entry in final.get("trace", []):
            print(format_trace(entry), file=trace_out)
        return final
    finally:
        if use_mcp:
            await mcp_client.close_mcp_client()


async def _run_traced(state: OdyxState, args: argparse.Namespace, trace_out: Any) -> OdyxState:
    """Run the graph inside a Langfuse trace, and print the tokens and their cost."""
    usage_collector = UsageCollector()
    # Nothing is saved, so there is no analysis whose ID the trace could have.
    with analysis_trace(str(uuid4()), metadata=build_analysis_metadata(state)) as trace:
        callbacks = [create_callback_handler(), usage_collector]
        final = await _run(state, args, trace_out, callbacks)
        report = final.get("final_report") or {}
        usage = usage_collector.to_dict()
        trace.update(
            output={name: report.get(name) for name in ("verdict", "confidence", "ev_pct")},
            metadata={**build_analysis_metadata(final), "usage": usage},
        )
    print(
        f"[usage] input_tokens={usage['input_tokens']} output_tokens={usage['output_tokens']} "
        f"cost_usd_est=${usage['cost_usd_estimate']:.6f} calls={usage['calls']} "
        f"langfuse_trace_id={trace.id if is_enabled() else 'disabled'}",
        file=trace_out,
    )
    return final


def print_report(state: OdyxState) -> None:
    """Print the final report for a human reader."""
    report = state.get("final_report")
    if not report:
        print("No report was produced.")
        return
    print(f"\nverdict     {report['verdict']}")
    print(f"confidence  {report['confidence']:.2f} (certainty of the analysis, not of winning)")
    print(f"ev_pct      {report['ev_pct']:+.2f}%")
    print(f"summary     {report['summary']}")
    if report.get("quick_mode_note"):
        print(f"note        {report['quick_mode_note']}")
    print(f"\n{report['narrative']}")
    for title, key in (
        ("Bull case", "bull_case"),
        ("Bear case", "bear_case"),
        ("Risk notes", "risk_notes"),
    ):
        if report[key]:
            print(f"\n{title}")
            for item in report[key]:
                print(f"  - {item}")
    if report["citations"]:
        print("\nCitations")
        # The numbers match the [1], [2] markers in the narrative.
        for number, item in enumerate(report["citations"], start=1):
            if item["kind"] == "precedent":
                text = f"{item['summary']} ({item['movement_type']}, {item['league']})"
            else:
                text = f"{item['source']}: {item['title']} ({item['url']})"
            print(f"  [{number}] {item['kind']}: {text}")


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the agent graph on one match.")
    parser.add_argument("--list-matches", action="store_true", help="print 10 matches and exit")
    parser.add_argument("--match-id", help="ID of the match, see --list-matches")
    parser.add_argument("--selection", choices=SELECTIONS)
    parser.add_argument("--depth", choices=("deep", "quick"), default="deep")
    parser.add_argument("--user-id", help="load this user's profile")
    parser.add_argument("--claim", help="something the user heard about the match")
    parser.add_argument("--bet-odds", type=float, help="decimal odds of the user's own bet")
    parser.add_argument("--bet-stake", type=float, help="stake of the user's own bet")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    parser.add_argument("--stream", action="store_true", help="print each node as it finishes")
    parser.add_argument("--mcp-timeout", type=int, help="seconds to wait for the MCP server")
    parser.add_argument(
        "--no-mcp",
        action="store_true",
        help="debugging aid: do not start the MCP server, so the run ends in NO_SIGNAL",
    )
    parser.add_argument(
        "--langfuse",
        action=argparse.BooleanOptionalAction,
        help="trace the run with Langfuse (default: LANGFUSE_ENABLED)",
    )
    args = parser.parse_args(argv)
    if not args.list_matches and not (args.match_id and args.selection):
        parser.error("--match-id and --selection are required")
    if args.mcp_timeout is not None and args.mcp_timeout < 1:
        parser.error("--mcp-timeout must be at least 1")
    if args.bet_odds is not None and args.bet_odds <= 1:
        parser.error("--bet-odds must be above 1")
    if args.bet_stake is not None and args.bet_odds is None:
        parser.error("--bet-stake needs --bet-odds")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        # Windows consoles often default to an encoding that lacks characters LLMs use.
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    if args.list_matches:
        return list_matches()

    bet_context = None
    if args.bet_odds is not None:
        bet_context = {
            "selection": args.selection,
            "user_odds": args.bet_odds,
            "stake": args.bet_stake,
            "bet_type": "single",
        }
    state = new_state(
        match_id=args.match_id,
        selection=args.selection,
        depth_mode=args.depth,
        user_id=args.user_id,
        user_claim=args.claim,
        bet_context=bet_context,
    )

    # With --json, stdout holds nothing but the JSON.
    trace_out = sys.stderr if args.json else sys.stdout
    if args.langfuse is not None:
        # Only in this process. It also covers the tool calls, which check the setting themselves.
        get_settings().langfuse_enabled = args.langfuse
    if args.langfuse and not is_enabled():
        print("Langfuse is off: a key or LANGFUSE_HOST is empty.", file=sys.stderr)
    try:
        final = asyncio.run(_run_traced(state, args, trace_out))
    finally:
        shutdown_langfuse()

    if args.json:
        print(json.dumps({key: final.get(key) for key in JSON_KEYS}, indent=2, ensure_ascii=False))
    else:
        print_report(final)

    errors = final.get("errors", [])
    for error in errors:
        print(f"ERROR {error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
