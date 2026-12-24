"""List the tools of the Odie MCP server, or call one.

Usage: python -m scripts.inspect_mcp list
       python -m scripts.inspect_mcp call get_match_info --args '{"match_id": "..."}'
"""

import argparse
import asyncio
import io
import json
import sys
from collections.abc import Sequence
from typing import Any

from app.core.config import get_settings
from app.mcp_server.client import OdyxMCPClient

DESCRIPTION_CHARS = 80


def json_object(value: str) -> dict[str, Any]:
    """Argparse type for a JSON object."""
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as error:
        raise argparse.ArgumentTypeError(f"invalid JSON: {error}") from error
    if not isinstance(parsed, dict):
        raise argparse.ArgumentTypeError("must be a JSON object")
    return parsed


async def list_tools(client: OdyxMCPClient) -> None:
    tools = await client.list_tools()
    if not tools:
        print("No MCP tools found")
        return
    width = max(len(tool["name"]) for tool in tools)
    for tool in tools:
        description = " ".join(tool["description"].split())
        if len(description) > DESCRIPTION_CHARS:
            description = description[: DESCRIPTION_CHARS - 1] + "…"
        print(f"{tool['name']:<{width}} | {description}")


async def inspect(args: argparse.Namespace) -> None:
    timeout = get_settings().mcp_startup_timeout_seconds
    async with OdyxMCPClient(timeout_seconds=timeout) as client:
        if args.command == "list":
            await list_tools(client)
        else:
            result = await client.call_tool(args.tool, **args.args)
            print(json.dumps(result, indent=2, ensure_ascii=False))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect the Odie MCP server.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list the tools")
    call = commands.add_parser("call", help="call a tool and print its result")
    call.add_argument("tool")
    call.add_argument("--args", type=json_object, default={}, help="arguments as a JSON object")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        # Windows consoles often default to an encoding that lacks some characters.
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    try:
        asyncio.run(inspect(args))
    except Exception as error:
        print(f"ERROR {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
