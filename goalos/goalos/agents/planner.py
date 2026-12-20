from __future__ import annotations

from typing import Any


class PlannerAgent:
    """Generate milestones and tasks from a structured goal."""

    def plan(self, goal: dict[str, Any]) -> dict[str, Any]:
        title = goal.get("title") or "Goal"
        deliverables = goal.get("deliverables") or ["architecture", "implementation", "demo"]
        criteria = goal.get("acceptance_criteria") or []

        milestones = [
            {
                "title": "Foundation & Research",
                "description": "Study requirements and gather references",
                "order_index": 0,
                "acceptance_criteria": ["Research notes saved", "Knowledge base created"],
            },
            {
                "title": "Implementation",
                "description": f"Build core system for: {title}",
                "order_index": 1,
                "acceptance_criteria": ["Core modules implemented", "Sandbox validated"],
            },
            {
                "title": "Verification & Delivery",
                "description": "Verify acceptance criteria and package deliverables",
                "order_index": 2,
                "acceptance_criteria": criteria or ["Verifier passed", "Artifacts ready"],
            },
        ]

        tasks = [
            {
                "title": "Parse and confirm goal structure",
                "description": "Validate goal fields and clarifying questions",
                "milestone_index": 0,
                "priority": 10,
                "required_agent": "goal_manager",
                "required_tools": ["memory.write"],
                "acceptance_criteria": ["Goal persisted", "Criteria captured"],
                "risk_level": "low",
            },
            {
                "title": "Research Agent Harness references",
                "description": "Collect docs on sandbox, durable execution, multi-agent",
                "milestone_index": 0,
                "priority": 9,
                "required_agent": "researcher",
                "required_tools": ["search.web", "workspace.write"],
                "acceptance_criteria": ["Research notes with sources"],
                "risk_level": "low",
            },
            {
                "title": "Implement Agent Loop and Tool Gateway",
                "description": "ReAct loop, policy engine, persistence checkpoints",
                "milestone_index": 1,
                "priority": 8,
                "required_agent": "executor",
                "required_tools": ["workspace.write", "sandbox.exec"],
                "acceptance_criteria": ["Loop runs", "Policy allow/deny/ask works"],
                "risk_level": "medium",
            },
            {
                "title": "Validate Sandbox isolation",
                "description": "Run sandbox command with resource limits and logging",
                "milestone_index": 1,
                "priority": 7,
                "required_agent": "executor",
                "required_tools": ["sandbox.exec"],
                "acceptance_criteria": ["Command logged", "Exit code captured"],
                "risk_level": "high",
            },
            {
                "title": "Produce deliverables",
                "description": f"Generate: {', '.join(map(str, deliverables))}",
                "milestone_index": 2,
                "priority": 6,
                "required_agent": "executor",
                "required_tools": ["artifact.create"],
                "acceptance_criteria": ["All deliverables registered"],
                "risk_level": "medium",
            },
            {
                "title": "Run Verification Agent",
                "description": "Check acceptance criteria, evidence coverage, artifacts",
                "milestone_index": 2,
                "priority": 5,
                "required_agent": "verifier",
                "required_tools": [],
                "acceptance_criteria": ["Verifier returned passed"],
                "risk_level": "low",
            },
        ]
        return {"milestones": milestones, "tasks": tasks}
