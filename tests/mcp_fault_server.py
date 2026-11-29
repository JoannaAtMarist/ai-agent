"""Stdio MCP server that misbehaves on purpose.

Tests launch this file as a real MCP process. It is not the garden-plan server
and it is not an in-process substitute for one.
"""
from __future__ import annotations

import os
import time

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("garden-plan-fault", log_level="ERROR")


@mcp.tool(structured_output=False)
def list_saved_garden_plans() -> str:
    """Return a faulty list response, or wait until the client times out."""
    mode = os.environ.get("MCP_FAULT", "malformed")
    if mode == "timeout":
        time.sleep(30)
        return '{"ok": true, "plans": []}'
    if mode == "malformed":
        return "this is not json"
    return '{"ok": true, "plans": []}'


@mcp.tool(structured_output=False)
def read_saved_garden_plan(plan_id: str) -> str:
    """Return a response that is not a saved plan."""
    return "this is not json"


@mcp.tool(structured_output=False)
def write_saved_garden_plan(plan_id: str) -> str:
    """Write tool. The agent must not offer or invoke it."""
    return '{"ok": true, "written": true}'


if __name__ == "__main__":
    mcp.run(transport="stdio")
