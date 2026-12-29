#!/usr/bin/env python3
"""内置 MCP stdio Server：tools/list + tools/call(echo)。兼容 mcp 2.x。"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

mcp = MCPServer("goalos-echo")


@mcp.tool()
def echo(message: str) -> str:
    """Echo a message via MCP protocol."""
    return message


if __name__ == "__main__":
    mcp.run(transport="stdio")
