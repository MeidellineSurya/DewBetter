"""Start DewBetter's read-only MCP server over stdio (DECISION_LOG.md D-064).

Claude Code starts it from the repo's .mcp.json; to run it by hand, from the repo root:
    backend/.venv/bin/python backend/scripts/mcp_server.py

It works from any directory: it moves to backend/ first, so backend/.env (DATABASE_URL) loads
the same way it does for the API. Nothing is printed to stdout except the protocol.
"""

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
# Before importing app: the settings read .env from the working directory.
os.chdir(BACKEND)
sys.path.insert(0, str(BACKEND))

from app.mcp_server.server import main  # noqa: E402

if __name__ == "__main__":
    main()
