"""
01-mcp-starter / server.py
==========================

A minimal MCP (Model Context Protocol) server built with FastMCP from the
official Python MCP SDK.

WHY MCP?
  MCP is a standard way to expose "tools" to any LLM agent. Write a tool once
  as an MCP server and any MCP-compatible client can use it: this repo's
  LangGraph agent, IronClaw, Claude Desktop, Cursor, and others. You don't
  rewrite glue code every time you change frameworks.

HOW IT RUNS:
  You normally don't run this file yourself. agent.py launches it as a
  subprocess and talks to it over stdio (stdin/stdout). That's the simplest and
  most secure transport: no open ports, nothing exposed on the network.

  To poke at it manually with the MCP Inspector:
      mcp dev server.py

IMPORTANT (stdio servers):
  Never print() to stdout in a stdio server. stdout carries the MCP protocol
  messages, so stray prints corrupt the stream. Log to stderr instead.
"""

import logging
import sys
from datetime import date as Date

from mcp.server.fastmcp import FastMCP

# Log to stderr (see the note above about stdout).
logging.basicConfig(stream=sys.stderr, level=logging.INFO)
log = logging.getLogger("campus-rooms")

# The server name is what clients see when they list connected servers.
mcp = FastMCP("campus-rooms")

# ---------------------------------------------------------------------------
# Mock data. In your project, replace this with a real data source (a database,
# a Google Sheet, a campus API). Keep the tool *interface* the same and the
# agent won't need to change.
# ---------------------------------------------------------------------------
ROOMS = {
    "LH-101": {"capacity": 120, "booked": {"10:00", "14:00"}},
    "LH-102": {"capacity": 60, "booked": {"09:00"}},
    "LAB-3": {"capacity": 30, "booked": set()},
}
VALID_SLOTS = {"09:00", "10:00", "11:00", "12:00", "14:00", "15:00", "16:00"}


@mcp.tool()
def check_room_availability(room_id: str, date: str, slot: str) -> dict:
    """Check whether a campus room is free for a one-hour slot.

    Args:
        room_id: Room code, e.g. "LH-101", "LH-102", "LAB-3".
        date: Date in ISO format YYYY-MM-DD.
        slot: Start time in 24h HH:MM, on the hour, between 09:00 and 16:00.
    """
    # The docstring and type hints above are NOT just for humans. FastMCP turns
    # them into the JSON schema the LLM reads when deciding how to call the
    # tool. Clear descriptions mean fewer bad tool calls, and fewer wasted tokens.

    # Validate everything. Treat LLM-generated arguments like untrusted user
    # input, because that's exactly what they are.
    room = ROOMS.get(room_id.upper())
    if room is None:
        return {"ok": False, "error": f"Unknown room '{room_id}'. Known rooms: {sorted(ROOMS)}"}
    try:
        Date.fromisoformat(date)
    except ValueError:
        return {"ok": False, "error": f"Bad date '{date}'. Use YYYY-MM-DD."}
    if slot not in VALID_SLOTS:
        return {"ok": False, "error": f"Bad slot '{slot}'. Valid slots: {sorted(VALID_SLOTS)}"}

    available = slot not in room["booked"]
    log.info("check_room_availability %s %s %s -> %s", room_id, date, slot, available)
    return {
        "ok": True,
        "room_id": room_id.upper(),
        "date": date,
        "slot": slot,
        "available": available,
        "capacity": room["capacity"],
    }


if __name__ == "__main__":
    # The default transport is stdio, which is what agent.py expects.
    mcp.run()
