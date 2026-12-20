from __future__ import annotations

import logging
from typing import Any

from goalos.config import settings
from goalos.governance.registry import ToolRegistry, ToolSpec
from goalos.schemas.enums import RiskLevel

log = logging.getLogger("goalos.mcp")


class MCPGateway:
    """
    MCP tool discovery + invocation facade (Harness §11 / §23).
    Registers discovered MCP tools into ToolRegistry; Tool Gateway still owns risk policy.
    """

    def __init__(self) -> None:
        self._tools: dict[str, dict[str, Any]] = {}
        self._clients: list[Any] = []

    @property
    def enabled(self) -> bool:
        return bool(settings.mcp_enabled)

    async def discover_and_register(self, registry: ToolRegistry) -> int:
        if not self.enabled:
            return 0
        count = 0
        for spec in settings.mcp_servers:
            try:
                tools = await self._list_tools_from_spec(spec)
                for t in tools:
                    name = f"mcp.{t['name']}"
                    self._tools[name] = {**t, "server": spec}
                    registry.register(
                        ToolSpec(
                            name=name,
                            description=t.get("description") or f"MCP tool {t['name']}",
                            schema=t.get("inputSchema") or {"type": "object"},
                            risk_level=RiskLevel.MEDIUM,
                            side_effect=True,
                        )
                    )
                    count += 1
            except Exception as exc:  # noqa: BLE001
                log.warning("MCP discover failed for %s: %s", spec, exc)
        # Always expose a local echo MCP-compatible tool for demos without external servers
        if registry.get("mcp.echo") is None:
            registry.register(
                ToolSpec(
                    name="mcp.echo",
                    description="Built-in MCP-compatible echo tool for harness demos",
                    schema={"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]},
                    risk_level=RiskLevel.LOW,
                    side_effect=False,
                )
            )
            self._tools["mcp.echo"] = {"name": "echo", "server": "builtin"}
            count += 1
        return count

    async def call(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if tool_name == "mcp.echo":
            return {"ok": True, "echo": arguments.get("message", ""), "protocol": "mcp"}
        meta = self._tools.get(tool_name)
        if not meta:
            return {"ok": False, "error": f"unknown MCP tool {tool_name}"}
        # Placeholder for full stdio/SSE MCP session; discovery already registered schema
        return {
            "ok": False,
            "error": "External MCP server invocation requires configured mcp_servers runtime",
            "tool": tool_name,
            "server": meta.get("server"),
            "arguments": arguments,
        }

    async def _list_tools_from_spec(self, spec: str) -> list[dict[str, Any]]:
        """
        Spec formats:
          - stdio://command arg1 arg2
        Uses official `mcp` Python SDK when available.
        """
        if not spec.startswith("stdio://"):
            return []
        command = spec[len("stdio://") :].strip()
        if not command:
            return []
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError:
            log.warning("mcp package not installed")
            return []

        parts = command.split()
        params = StdioServerParameters(command=parts[0], args=parts[1:], env=None)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                return [
                    {
                        "name": t.name,
                        "description": getattr(t, "description", "") or "",
                        "inputSchema": getattr(t, "inputSchema", {}) or {},
                    }
                    for t in listed.tools
                ]


mcp_gateway = MCPGateway()
