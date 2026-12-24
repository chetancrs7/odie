"""Entrypoint used by the MCP client to spawn the Odie MCP server as a subprocess."""

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
os.chdir(BACKEND_DIR)
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.mcp_server.server import mcp  # noqa: E402

if __name__ == "__main__":
    mcp.run(show_banner=False, log_level="WARNING")
