from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from goalos.config import settings
from goalos.governance.registry import ToolRegistry, ToolSpec
from goalos.schemas.enums import RiskLevel

log = logging.getLogger("goalos.mcp")


class MCPGateway:
    """验收：MCP 协议发现与调用（Harness §11 / §23）。"""

    def __init__(self) -> None:
        self._tools: dict[str, dict[str, Any]] = {}

    @property
    def enabled(self) -> bool:
        return bool(settings.mcp_enabled)

    async def discover_and_register(self, registry: ToolRegistry) -> int:
        if not self.enabled:
            if settings.require_stack:
                raise RuntimeError("验收要求 MCP（GOALOS_MCP_ENABLED=true）")
            return 0
        if not settings.mcp_servers:
            raise RuntimeError("验收要求配置至少一个 GOALOS_MCP_SERVERS（stdio://...）")

        count = 0
        for spec in settings.mcp_servers:
            tools = await self._list_tools_from_spec(spec)
            for t in tools:
                name = f"mcp.{t['name']}"
                self._tools[name] = {**t, "server": spec}
                if registry.get(name) is None:
                    registry.register(
                        ToolSpec(
                            name=name,
                            description=t.get("description") or f"MCP tool {t['name']}",
                            schema=t.get("inputSchema") or {"type": "object"},
                            risk_level=RiskLevel.LOW if t["name"] == "echo" else RiskLevel.MEDIUM,
                            side_effect=t["name"] != "echo",
                        )
                    )
                count += 1
        if count == 0 and settings.require_stack:
            raise RuntimeError("MCP 发现结果为空；验收要求至少一个 MCP 工具")
        log.info("MCP registered %s tools", count)
        return count

    async def call(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        meta = self._tools.get(tool_name)
        if not meta:
            return {"ok": False, "error": f"unknown MCP tool {tool_name}"}
        server = meta.get("server")
        short = meta.get("name") or tool_name.removeprefix("mcp.")
        try:
            result = await self._call_tool(str(server), short, arguments)
            return {"ok": True, "protocol": "mcp", "tool": tool_name, "data": result}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc), "tool": tool_name}

    @asynccontextmanager
    async def _session(self, spec: str) -> AsyncIterator[Any]:
        if not spec.startswith("stdio://"):
            raise RuntimeError(f"仅支持 stdio:// MCP，当前={spec}")
        command = spec[len("stdio://") :].strip()
        parts = command.split()
        if not parts:
            raise RuntimeError("空 MCP 命令")

        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(command=parts[0], args=parts[1:], env=None)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session

    async def _list_tools_from_spec(self, spec: str) -> list[dict[str, Any]]:
        try:
            async with self._session(spec) as session:
                listed = await session.list_tools()
                return [
                    {
                        "name": t.name,
                        "description": getattr(t, "description", "") or "",
                        "inputSchema": getattr(t, "inputSchema", None)
                        or getattr(t, "input_schema", None)
                        or {},
                    }
                    for t in listed.tools
                ]
        except Exception as exc:  # noqa: BLE001
            log.error("MCP discover failed for %s: %s", spec, exc)
            if settings.require_stack:
                raise
            return []

    async def _call_tool(self, spec: str, name: str, arguments: dict[str, Any]) -> Any:
        async with self._session(spec) as session:
            result = await session.call_tool(name, arguments)
            # 规范化输出
            content = getattr(result, "content", None)
            if content is None:
                return result
            texts = []
            for block in content:
                text = getattr(block, "text", None)
                if text is not None:
                    texts.append(text)
                else:
                    texts.append(str(block))
            return {"content": texts, "isError": bool(getattr(result, "isError", False))}


mcp_gateway = MCPGateway()
