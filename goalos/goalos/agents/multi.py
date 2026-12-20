from __future__ import annotations

from typing import Any

from goalos.agents.planner import PlannerAgent
from goalos.agents.researcher import ResearchAgent
from goalos.agents.verifier import VerificationAgent


class MultiAgentOrchestrator:
    """Supervisor pattern with Agent-as-Tool and handoff support."""

    def __init__(self) -> None:
        self.planner = PlannerAgent()
        self.researcher = ResearchAgent()
        self.verifier = VerificationAgent()
        self.agents = {
            "planner": self.planner,
            "researcher": self.researcher,
            "verifier": self.verifier,
            "goal_manager": self,
            "executor": self,
            "reviewer": self,
            "memory_agent": self,
        }

    def list_agents(self) -> list[str]:
        return list(self.agents.keys())

    async def handoff(self, agent_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        if agent_name == "planner":
            plan = self.planner.plan(payload.get("goal", payload))
            return {"agent": "planner", "result": plan}
        if agent_name == "researcher":
            result = self.researcher.search(payload.get("query", ""))
            return {"agent": "researcher", "result": result}
        if agent_name == "verifier":
            result = self.verifier.verify(payload)
            return {"agent": "verifier", "result": result.model_dump()}
        if agent_name in ("executor", "goal_manager", "reviewer", "memory_agent"):
            return {
                "agent": agent_name,
                "result": {"status": "acknowledged", "payload_keys": list(payload.keys())},
            }
        return {"agent": agent_name, "error": f"unknown agent {agent_name}"}

    async def parallel(self, calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        results = []
        for call in calls:
            name = call.get("agent_name", "researcher")
            timeout = call.get("timeout_seconds", 30)
            try:
                # Simple sequential with timeout metadata; real parallelism can use asyncio.gather
                out = await self.handoff(name, call.get("payload", {}))
                out["timeout_seconds"] = timeout
                results.append(out)
            except Exception as exc:  # noqa: BLE001
                results.append({"agent": name, "error": str(exc)})
        return self.merge_results(results)

    @staticmethod
    def merge_results(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return results
