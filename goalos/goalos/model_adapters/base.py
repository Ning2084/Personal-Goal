from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any

from goalos.config import settings
from goalos.schemas.enums import ActionType, RiskLevel, TaskStatus
from goalos.schemas.models import AgentAction, GoalParsed


_ACTION_TYPES = (
    "READ_CONTEXT",
    "READ_WORKSPACE",
    "SEARCH",
    "DELEGATE_AGENT",
    "CREATE_TASK",
    "UPDATE_TASK",
    "EXECUTE_SANDBOX",
    "WRITE_WORKSPACE",
    "CREATE_ARTIFACT",
    "REQUEST_USER_INPUT",
    "REQUEST_APPROVAL",
    "RUN_VERIFIER",
    "REPLAN",
    "PAUSE_GOAL",
    "COMPLETE_GOAL",
    "tool_call",
)


def _loads_json_loose(content: str) -> dict[str, Any]:
    """解析模型返回的 JSON：去 markdown 围栏、取首个对象、允许字符串内控制字符。"""
    text = (content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    if start < 0:
        raise ValueError("模型未返回 JSON 对象")
    chunk = text[start:]
    chunk = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", chunk)
    decoder = json.JSONDecoder(strict=False)
    try:
        data, _ = decoder.raw_decode(chunk)
    except json.JSONDecodeError:
        end = chunk.rfind("}")
        if end < 0:
            raise
        data, _ = decoder.raw_decode(chunk[: end + 1])
    if not isinstance(data, dict):
        raise ValueError(f"模型未返回 JSON 对象: {type(data).__name__}")
    return data


def _normalize_agent_action(data: dict[str, Any]) -> dict[str, Any]:
    """把 DeepSeek 等模型的别名/嵌套结构归一成 AgentAction 字段。"""
    # 常见包装
    for key in ("action", "result", "data", "response", "decision"):
        inner = data.get(key)
        if isinstance(inner, dict) and (
            "action_type" in inner or "tool_name" in inner or inner.get("type") in _ACTION_TYPES
        ):
            data = dict(inner)
            break

    if "action_type" not in data:
        alias = data.get("type") or data.get("action") or data.get("name") or data.get("actionType")
        if isinstance(alias, str) and alias not in ("json_object", "object", "json", "string", "array"):
            data["action_type"] = alias
        elif isinstance(data.get("tool_name"), str):
            tool = data["tool_name"]
            tool_map = {
                "search.web": "SEARCH",
                "sandbox.exec": "EXECUTE_SANDBOX",
                "workspace.write": "WRITE_WORKSPACE",
                "workspace.read": "READ_WORKSPACE",
                "artifact.create": "CREATE_ARTIFACT",
                "task.update": "UPDATE_TASK",
            }
            data["action_type"] = tool_map.get(tool, "tool_call")

    if not data.get("reason"):
        data["reason"] = (
            data.get("explanation")
            or data.get("rationale")
            or data.get("thought")
            or data.get("message")
            or "LLM action"
        )

    # 若仍像 response_format 回显，无法当作动作
    if data.get("action_type") in (None, "json_object", "object", "json"):
        raise ValueError(f"无法从模型输出解析 action_type: {list(data.keys())}")

    if "arguments" not in data or not isinstance(data.get("arguments"), dict):
        args = data.get("args") or data.get("params") or data.get("parameters")
        data["arguments"] = args if isinstance(args, dict) else {}

    return data


class ModelAdapter(ABC):
    @abstractmethod
    async def complete_json(self, system: str, user: str) -> dict[str, Any]:
        raise NotImplementedError

    async def parse_goal(self, text: str, *, kind: str = "", known: dict[str, Any] | None = None) -> GoalParsed:
        from goalos.life_goals.interrupts import intake_prompt

        data = await self.complete_json(
            (
                "You extract structured personal goals. "
                "Return ONE JSON object including the following keys and the additional facts and items when requested: "
                "title (string), description (string), deadline (string|null), "
                "weekly_hours (number|null), current_level (object), "
                "deliverables (string[]), constraints (string[]), "
                "acceptance_criteria (string[]), background (string|null), "
                "clarifying_questions (string[]). "
                "Use Chinese for user-facing string values when the input is Chinese. "
                "clarifying_questions: only ask if critical fields are missing "
                "(deadline/weekly hours/scope); max 3; otherwise return []. "
                "Do not wrap in markdown." + (intake_prompt(kind, known) if kind else "")
            ),
            text,
        )
        # DeepSeek 等模型偶发用 goal/timeframe 等别名，做轻量归一化
        if "title" not in data and isinstance(data.get("goal"), str):
            data["title"] = data["goal"]
        if kind and (not isinstance(data.get("title"), str) or not data["title"].strip()):
            data["title"] = text.strip()[:36]
        for field in ("items", "facts", "current_level", "deliverables", "constraints", "acceptance_criteria", "clarifying_questions"):
            if data.get(field) is None:
                data.pop(field, None)
        if "description" not in data or not data.get("description"):
            data["description"] = text.strip()
        if data.get("weekly_hours") is None:
            wh = data.get("hours_per_week") or data.get("weeklyHours")
            if wh is not None:
                data["weekly_hours"] = wh
        return GoalParsed.model_validate(data)

    async def decide_action(self, context: dict[str, Any]) -> AgentAction:
        schema_hint = (
            "You are GoalOS Goal Manager. Return ONE JSON object for the next action. "
            "Required keys: action_type (string), reason (string). "
            f"action_type MUST be one of: {', '.join(_ACTION_TYPES)}. "
            "Optional keys: task_id, tool_name, arguments (object), expected_outcome, "
            "risk_level (low|medium|high|critical), requires_approval (boolean), "
            "success_criteria (string[]), agent_name. "
            "When essential details are missing, use tool_name=request_user_input, action_type=tool_call. "
            "arguments.items must contain {key,question,options:[{value},{value}]} with 2 different options per question. "
            "Use preference keys from the task and ask only for missing information. "
            "If no real tasks exist, prefer action_type=REPLAN. "
            "If waiting for approvals, prefer PAUSE_GOAL. "
            "Prefer executing existing READY tasks via tool_name + task_id. "
            "CREATE_TASK must include a concrete Chinese title in arguments.title; never create empty/New task. "
            "Do NOT return response_format metadata. Do NOT wrap in markdown."
        )
        raw = await self.complete_json(
            schema_hint,
            json.dumps(context, ensure_ascii=False, default=str)[:12000],
        )
        try:
            data = _normalize_agent_action(raw)
            return AgentAction.model_validate(data)
        except Exception:
            # 模型输出失控时：用确定性规划器走一步，避免 Temporal 整轮失败
            import logging

            logging.getLogger("goalos.adapter").warning(
                "LLM action invalid keys=%s; falling back to heuristic step",
                list(raw.keys()) if isinstance(raw, dict) else type(raw),
            )
            fallback = HeuristicAdapter()._decide_heuristic(
                json.dumps(context, ensure_ascii=False, default=str)
            )
            return AgentAction.model_validate(fallback)


class HeuristicAdapter(ModelAdapter):
    """Deterministic planner/executor used when no LLM API key is configured."""

    async def complete_json(self, system: str, user: str) -> dict[str, Any]:
        if "extract structured personal goals" in system.lower() or "extract" in system.lower():
            return self._parse_goal_heuristic(user)
        return self._decide_heuristic(user)

    def _parse_goal_heuristic(self, text: str) -> dict[str, Any]:
        title = text.strip().split("\n")[0][:80] or "生活任务"
        # 旧 Agent Harness 启发式已移除；仅做轻量标题/背景抽取，kind 由 API 强制指定
        return {
            "title": title if len(title) > 4 else "生活订阅任务",
            "description": text.strip(),
            "deadline": None,
            "weekly_hours": None,
            "current_level": {},
            "deliverables": [],
            "constraints": [],
            "acceptance_criteria": [],
            "background": text.strip()[:500],
            "clarifying_questions": [],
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


class DeepSeekAdapter(ModelAdapter):
    """所有功能调用经 DeepSeek API Key（GOALOS_DEEPSEEK_*）。"""

    def __init__(self) -> None:
        from goalos.llm.deepseek import get_deepseek_client

        self._ds = get_deepseek_client()
        self.model = self._ds.model

    async def parse_goal(self, text: str, *, kind: str = "", known=None) -> GoalParsed:
        if not kind:
            return await super().parse_goal(text)
        from goalos.life_goals.harness import decide
        return await decide(self._ds, kind, text, known)

    async def decide_action(self, context: dict[str, Any]) -> AgentAction:
        from goalos.life_goals.harness import ASK, input_tool
        from goalos.observability.execution import ModelError

        kind = context["goal"].get("kind") or ""
        choices = [name for name in _ACTION_TYPES if name != "REQUEST_USER_INPUT"]
        step = {"type": "function", "function": {
            "name": "execute_step", "description": "执行一个计划步骤或申请相应的工具权限。",
            "parameters": {"type": "object", "required": ["action_type", "reason"],
                "additionalProperties": False, "properties": {
                    "action_type": {"type": "string", "enum": choices},
                    "reason": {"type": "string", "description": "简短说明这一步的目的"},
                    "task_id": {"type": "string"}, "tool_name": {"type": "string"},
                    "arguments": {"type": "object"}, "agent_name": {"type": "string"},
                    "risk_level": {"type": "string", "enum": [r.value for r in RiskLevel]},
                    "requires_approval": {"type": "boolean"},
                }}}}
        prompt = (
            "根据任务快照选择一个工具。缺少关键条件时用 request_user_input，一次给出所有必要问题，"
            "每题提供至少两个具体选项，首项为推荐。已确认的信息不得再问。其他情况用 execute_step。"
            "没有子任务可 REPLAN，有 READY 子任务优先按 required_tools 执行并带上对应 task_id。"
            "创建任务需要具体的中文标题。待审批时暂停。完成前运行 RUN_VERIFIER。只能使用已有的任务编号。"
        )
        call_id, name, args = await self._ds.select_tool(
            prompt, json.dumps(context, ensure_ascii=False, default=str)[:12000], [input_tool(kind), step])
        if name == ASK:
            return AgentAction(action_type="tool_call", tool_name=ASK, tool_call_id=call_id,
                               reason="补充执行所需条件", task_id=args.get("task_id") or None,
                               arguments={"items": args.get("items")})
        if name != "execute_step" or args.get("action_type") not in choices or args.get("tool_name") == ASK:
            raise ModelError("invalid agent step")
        return AgentAction.model_validate({**args, "tool_call_id": call_id, "approval_source": "builtin"})

    async def complete_json(self, system: str, user: str) -> dict[str, Any]:
        return await self._ds.complete_json(system, user)


# 兼容旧引用名
OpenAIAdapter = DeepSeekAdapter


def get_adapter() -> ModelAdapter:
    """功能调用必须走 DeepSeek；仅 GOALOS_ALLOW_HEURISTIC=true 才允许启发式。"""
    if settings.deepseek_configured:
        try:
            return DeepSeekAdapter()
        except Exception as exc:
            if settings.allow_heuristic:
                return HeuristicAdapter()
            raise RuntimeError(f"DeepSeek Adapter 初始化失败，禁止启发式降级: {exc}") from exc
    if settings.allow_heuristic:
        return HeuristicAdapter()
    raise RuntimeError(
        "缺少 DeepSeek API Key。请配置 GOALOS_DEEPSEEK_API_KEY"
        "（或兼容旧项 GOALOS_OPENAI_API_KEY）。"
        "所有功能调用须经 DeepSeek；临时演示可设 GOALOS_ALLOW_HEURISTIC=true"
    )
