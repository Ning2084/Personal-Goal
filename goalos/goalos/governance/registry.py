from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable

from goalos.schemas.enums import RiskLevel


ToolHandler = Callable[..., Awaitable[dict[str, Any]]]


@dataclass
class ToolSpec:
    name: str
    description: str
    schema: dict[str, Any]
    risk_level: RiskLevel = RiskLevel.LOW
    handler: ToolHandler | None = None
    side_effect: bool = False


@dataclass
class ToolRegistry:
    tools: dict[str, ToolSpec] = field(default_factory=dict)

    def register(self, spec: ToolSpec) -> None:
        self.tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self.tools.get(name)

    def list_tools(self) -> list[ToolSpec]:
        return list(self.tools.values())


def default_registry() -> ToolRegistry:
    reg = ToolRegistry()
    from goalos.life_goals.harness import input_tool

    hitl = input_tool()["function"]
    specs = [
        ToolSpec(name=hitl["name"], description=hitl["description"], schema=hitl["parameters"]),
        ToolSpec(
            name="workspace.read",
            description="Read a file from the goal workspace",
            schema={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
            risk_level=RiskLevel.LOW,
        ),
        ToolSpec(
            name="workspace.write",
            description="Write a file into the goal workspace",
            schema={
                "type": "object",
                "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                "required": ["path", "content"],
            },
            risk_level=RiskLevel.MEDIUM,
            side_effect=True,
        ),
        ToolSpec(
            name="workspace.list",
            description="List files in workspace",
            schema={"type": "object", "properties": {"path": {"type": "string"}}},
            risk_level=RiskLevel.LOW,
        ),
        ToolSpec(
            name="sandbox.exec",
            description="Execute a command in an isolated sandbox",
            schema={
                "type": "object",
                "properties": {
                    "command": {"type": "string"},
                    "timeout_seconds": {"type": "integer"},
                },
                "required": ["command"],
            },
            risk_level=RiskLevel.HIGH,
            side_effect=True,
        ),
        ToolSpec(
            name="search.web",
            description="Search the web for research material (stub/local knowledge)",
            schema={"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
            risk_level=RiskLevel.LOW,
        ),
        ToolSpec(
            name="memory.write",
            description="Persist a memory entry",
            schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "content": {"type": "string"},
                    "source": {"type": "string"},
                    "importance": {"type": "number"},
                },
                "required": ["layer", "content"],
            },
            risk_level=RiskLevel.LOW,
            side_effect=True,
        ),
        ToolSpec(
            name="artifact.create",
            description="Register an artifact deliverable",
            schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["name", "path", "content"],
            },
            risk_level=RiskLevel.MEDIUM,
            side_effect=True,
        ),
        ToolSpec(
            name="task.update",
            description="Update task status/result",
            schema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "string"},
                    "status": {"type": "string"},
                    "result_summary": {"type": "string"},
                },
                "required": ["task_id", "status"],
            },
            risk_level=RiskLevel.MEDIUM,
            side_effect=True,
        ),
        ToolSpec(
            name="network.request",
            description="Make an outbound network request",
            schema={
                "type": "object",
                "properties": {"url": {"type": "string"}, "method": {"type": "string"}},
                "required": ["url"],
            },
            risk_level=RiskLevel.CRITICAL,
            side_effect=True,
        ),
    ]
    for s in specs:
        reg.register(s)
    return reg
