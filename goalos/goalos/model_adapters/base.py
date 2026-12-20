from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any

from goalos.config import settings
from goalos.schemas.enums import ActionType, RiskLevel, TaskStatus
from goalos.schemas.models import AgentAction, GoalParsed


class ModelAdapter(ABC):
    @abstractmethod
    async def complete_json(self, system: str, user: str) -> dict[str, Any]:
        raise NotImplementedError

    async def parse_goal(self, text: str) -> GoalParsed:
        data = await self.complete_json(
            "You extract structured personal goals as JSON.",
            text,
        )
        return GoalParsed.model_validate(data)

    async def decide_action(self, context: dict[str, Any]) -> AgentAction:
        data = await self.complete_json(
            "You are GoalOS Goal Manager. Return ONE structured action JSON.",
            json.dumps(context, ensure_ascii=False, default=str),
        )
        return AgentAction.model_validate(data)


class HeuristicAdapter(ModelAdapter):
    """Deterministic planner/executor used when no LLM API key is configured."""

    async def complete_json(self, system: str, user: str) -> dict[str, Any]:
        if "extract structured personal goals" in system.lower() or "extract" in system.lower():
            return self._parse_goal_heuristic(user)
        return self._decide_heuristic(user)

    def _parse_goal_heuristic(self, text: str) -> dict[str, Any]:
        weeks = None
        m = re.search(r"(\d+)\s*周", text)
        if m:
            weeks = int(m.group(1))
        hours = None
        m = re.search(r"每周.*?(\d+)\s*小时", text)
        if m:
            hours = float(m.group(1))

        deliverables = []
        for key in ["代码", "架构文档", "演示", "面试", "报告", "实验"]:
            if key in text:
                deliverables.append(key)

        criteria = [
            "可以创建一个长期 Goal",
            "Agent 能够自主拆解任务",
            "任务状态可以持久化",
            "Agent 可以暂停和恢复",
            "工具调用支持权限策略",
            "高风险工具调用需要人工审批",
            "最终结果可以通过 Verifier 验证",
        ]
        title = text.strip().split("\n")[0][:80] or "Untitled Goal"
        clarifying = []
        if not hours:
            clarifying.append("每周可投入多少小时？")
        if "截止" not in text and not weeks:
            clarifying.append("目标的截止日期是什么？")

        return {
            "title": title if len(title) > 8 else "Personal Goal",
            "description": text.strip(),
            "deadline": None,
            "weekly_hours": hours,
            "current_level": {},
            "deliverables": deliverables or ["可运行系统", "架构文档", "演示材料"],
            "constraints": ["使用 Python"] if "Python" in text or "python" in text.lower() else [],
            "acceptance_criteria": criteria,
            "background": text.strip()[:500],
            "clarifying_questions": clarifying,
        }

    def _decide_heuristic(self, user: str) -> dict[str, Any]:
        try:
            ctx = json.loads(user)
        except json.JSONDecodeError:
            ctx = {}

        phase = ctx.get("phase", "plan")
        tasks = ctx.get("tasks", [])
        artifacts = ctx.get("artifacts", [])
        pending_approvals = ctx.get("pending_approvals", [])
        goal = ctx.get("goal", {})

        if pending_approvals:
            return {
                "action_type": "PAUSE_GOAL",
                "reason": "Waiting for human approval",
                "risk_level": "low",
            }

        if phase == "plan" or not tasks:
            return {
                "action_type": "REPLAN",
                "reason": "Generate initial milestones and tasks from goal",
                "risk_level": "low",
            }

        done = {"SUCCEEDED", "SKIPPED", "CANCELLED", TaskStatus.SUCCEEDED.value}
        unfinished = [t for t in tasks if t.get("status") not in done]
        waiting = [t for t in unfinished if t.get("status") in ("WAITING_APPROVAL", TaskStatus.WAITING_APPROVAL.value)]
        if waiting:
            return {
                "action_type": "PAUSE_GOAL",
                "reason": "Task waiting for approval",
                "task_id": waiting[0]["id"],
                "risk_level": "low",
            }

        current = next(
            (t for t in unfinished if t.get("status") in ("RUNNING", "READY", "PENDING", TaskStatus.RUNNING.value, TaskStatus.READY.value, TaskStatus.PENDING.value)),
            unfinished[0] if unfinished else None,
        )

        if current and current.get("required_agent") == "goal_manager":
            return {
                "action_type": "UPDATE_TASK",
                "reason": "Confirm goal structure persisted",
                "task_id": current["id"],
                "tool_name": "task.update",
                "arguments": {
                    "task_id": current["id"],
                    "status": "SUCCEEDED",
                    "result_summary": "Goal structure confirmed",
                },
                "risk_level": "low",
            }

        if current and current.get("required_agent") == "researcher":
            return {
                "action_type": "SEARCH",
                "reason": "Research supporting material for the current task",
                "task_id": current["id"],
                "tool_name": "search.web",
                "arguments": {"query": current.get("title", goal.get("title", "agent harness"))},
                "risk_level": "low",
                "expected_outcome": "Collect research notes with sources",
            }

        sandbox_done = any(
            "Sandbox" in str(t.get("title", "")) and t.get("status") in done for t in tasks
        )
        sandbox_evidence = any(
            (isinstance(e, dict) and e.get("kind") == "sandbox") for e in (ctx.get("evidence") or [])
        )
        sandbox_tool_done = any(
            str(t.get("tool_name", "")) == "sandbox.exec" for t in (ctx.get("tool_calls") or [])
        )
        if current and "Sandbox" in current.get("title", "") and not sandbox_done:
            # If prior approved sandbox already left evidence, just close the task
            if sandbox_evidence or sandbox_tool_done:
                return {
                    "action_type": "UPDATE_TASK",
                    "reason": "Sandbox already executed with evidence; close task",
                    "task_id": current["id"],
                    "tool_name": "task.update",
                    "arguments": {
                        "task_id": current["id"],
                        "status": "SUCCEEDED",
                        "result_summary": "Sandbox validated (reuse prior execution evidence)",
                    },
                    "risk_level": "low",
                }
            return {
                "action_type": "EXECUTE_SANDBOX",
                "reason": "Validate sandbox execution for the task",
                "task_id": current["id"],
                "tool_name": "sandbox.exec",
                "arguments": {"command": "python -c \"print('goalos-sandbox-ok')\"", "timeout_seconds": 30},
                "risk_level": "high",
                "requires_approval": True,
                "expected_outcome": "Sandbox prints success marker",
            }

        if current and current.get("required_agent") in ("executor", "execution"):
            if not any("architecture" in str(a.get("name", "")).lower() for a in artifacts):
                return {
                    "action_type": "CREATE_ARTIFACT",
                    "reason": "Create architecture documentation artifact",
                    "task_id": current["id"],
                    "tool_name": "artifact.create",
                    "arguments": {
                        "name": "architecture.md",
                        "path": "artifacts/architecture.md",
                        "content": self._arch_doc(goal),
                    },
                    "risk_level": "medium",
                }
            if not any("demo" in str(a.get("name", "")).lower() or "面试" in str(a.get("name", "")) for a in artifacts):
                return {
                    "action_type": "CREATE_ARTIFACT",
                    "reason": "Create interview demo deliverable",
                    "task_id": current["id"],
                    "tool_name": "artifact.create",
                    "arguments": {
                        "name": "interview-demo.md",
                        "path": "artifacts/interview-demo.md",
                        "content": f"# Interview Demo\n\nGoal: {goal.get('title')}\n\nHarness highlights: ReAct loop, Tool Gateway, HITL, Sandbox, Memory, Verifier.\n",
                    },
                    "risk_level": "medium",
                }
            return {
                "action_type": "UPDATE_TASK",
                "reason": "Implementation deliverables produced",
                "task_id": current["id"],
                "tool_name": "task.update",
                "arguments": {
                    "task_id": current["id"],
                    "status": "SUCCEEDED",
                    "result_summary": "Artifacts produced for implementation milestone",
                },
                "risk_level": "low",
            }

        if current and current.get("required_agent") == "verifier":
            return {
                "action_type": "RUN_VERIFIER",
                "reason": "Run final verification gate",
                "task_id": current["id"],
                "risk_level": "low",
            }

        if unfinished:
            t = unfinished[0]
            return {
                "action_type": "UPDATE_TASK",
                "reason": "Advance unfinished task with accumulated evidence",
                "task_id": t["id"],
                "tool_name": "task.update",
                "arguments": {
                    "task_id": t["id"],
                    "status": "SUCCEEDED",
                    "result_summary": "Completed via GoalOS heuristic loop with evidence",
                },
                "risk_level": "low",
            }

        needed = goal.get("deliverables") or ["architecture", "demo", "code"]
        for d in needed:
            key = str(d).lower()
            if not any(key in str(a.get("name", "")).lower() or str(a.get("name", "")).lower() in key for a in artifacts):
                safe = key.replace(" ", "-")[:40]
                return {
                    "action_type": "CREATE_ARTIFACT",
                    "reason": f"Produce deliverable: {d}",
                    "tool_name": "artifact.create",
                    "arguments": {
                        "name": f"{safe}.md",
                        "path": f"artifacts/{safe}.md",
                        "content": f"# {d}\n\nDeliverable for {goal.get('title', 'Goal')}\n",
                    },
                    "risk_level": "medium",
                }

        return {
            "action_type": "RUN_VERIFIER",
            "reason": "All tasks done; verify acceptance criteria and evidence",
            "risk_level": "low",
        }

    @staticmethod
    def _arch_doc(goal: dict[str, Any]) -> str:
        return f"""# GoalOS Architecture

## Goal
{goal.get('title', '')}

## Description
{goal.get('description', '')}

## Components
- Goal Manager + ReAct Loop
- Tool Gateway + Policy Engine (allow/deny/ask)
- Sandbox Manager
- Four-layer Memory
- HITL Approvals
- Verification Agent
- PostgreSQL/SQLite persistence + Redis optional queue

## Acceptance Criteria
{chr(10).join('- ' + c for c in goal.get('acceptance_criteria', []))}
"""


class OpenAIAdapter(ModelAdapter):
    def __init__(self) -> None:
        from openai import AsyncOpenAI

        kwargs: dict[str, Any] = {"api_key": settings.openai_api_key}
        if settings.openai_base_url:
            kwargs["base_url"] = settings.openai_base_url
        self.client = AsyncOpenAI(**kwargs)
        self.model = settings.openai_model

    async def complete_json(self, system: str, user: str) -> dict[str, Any]:
        resp = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system + " Respond with JSON only."},
                {"role": "user", "content": user},
            ],
            response_format={"type": "json_object"},
            temperature=0.2,
        )
        content = resp.choices[0].message.content or "{}"
        return json.loads(content)


def get_adapter() -> ModelAdapter:
    if settings.openai_api_key:
        try:
            return OpenAIAdapter()
        except Exception:
            return HeuristicAdapter()
    return HeuristicAdapter()
