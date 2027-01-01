from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from goalos.agents.multi import MultiAgentOrchestrator
from goalos.agents.researcher import ResearchAgent
from goalos.db.models import (
    ApprovalRow,
    ArtifactRow,
    EvidenceRow,
    EventRow,
    GoalRow,
    UserRow,
    MemoryRow,
    TaskRow,
    ToolCallRow,
)
from goalos.governance.policy import PolicyEngine
from goalos.governance.registry import ToolRegistry, default_registry
from goalos.memory.service import MemoryService
from goalos.sandbox.manager import SandboxManager
from goalos.schemas.enums import ApprovalStatus, PolicyDecision, RiskLevel, TaskStatus
from goalos.schemas.models import AgentAction, PolicyResult
from goalos.workspace.service import WorkspaceService


class ToolGateway:
    def __init__(
        self,
        session: AsyncSession,
        registry: ToolRegistry | None = None,
        sandbox: SandboxManager | None = None,
        workspace: WorkspaceService | None = None,
        multi: MultiAgentOrchestrator | None = None,
    ):
        self.session = session
        self.registry = registry or default_registry()
        self.policy = PolicyEngine(self.registry)
        self.sandbox = sandbox or SandboxManager()
        self.workspace = workspace or WorkspaceService()
        self.multi = multi or MultiAgentOrchestrator()
        self.researcher = ResearchAgent()
        self._sandbox_by_goal: dict[str, str] = {}

    def check_policy(
        self,
        action: AgentAction,
        authorization_scope: list[str],
        *,
        goal_kind: str | None = None,
        approval_source: str | None = None,
        approval_mode: str | None = None,
    ) -> PolicyResult:
        return self.policy.evaluate(
            action,
            authorization_scope,
            goal_kind=goal_kind,
            approval_source=approval_source,
            approval_mode=approval_mode,
        )

    async def execute(
        self,
        goal_id: str,
        action: AgentAction,
        run_id: str | None = None,
        authorization_scope: list[str] | None = None,
        approved: bool = False,
        modified_arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        args = dict(action.arguments or {})
        if modified_arguments:
            args.update(modified_arguments)

        goal_row = await self.session.get(GoalRow, goal_id)
        goal_kind = getattr(goal_row, "kind", None) if goal_row else None
        approval_mode = "ask"
        if goal_row is not None:
            owner = await self.session.get(UserRow, goal_row.user_id)
            prefs = owner.preferences if owner and isinstance(owner.preferences, dict) else {}
            approval_mode = str(prefs.get("approval_mode") or "ask")
        policy = self.check_policy(
            action,
            authorization_scope or [],
            goal_kind=goal_kind,
            approval_source=getattr(action, "approval_source", None),
            approval_mode=approval_mode,
        )
        if policy.decision == PolicyDecision.DENY:
            self.session.add(
                EventRow(
                    goal_id=goal_id,
                    kind="policy_deny",
                    message=policy.reason or "policy deny",
                    payload={"tool": str(action.tool_name or action.action_type)},
                )
            )
            await self.session.flush()
            return {"ok": False, "error": policy.reason, "policy": policy.model_dump()}
        if policy.decision == PolicyDecision.ASK and not approved:
            approval = await self.create_approval(goal_id, action, policy, run_id=run_id)
            return {
                "ok": False,
                "needs_approval": True,
                "approval_id": approval.id,
                "policy": policy.model_dump(),
            }

        idem_key = self._idempotency_key(goal_id, action.tool_name or str(action.action_type), args)
        existing = (
            await self.session.execute(select(ToolCallRow).where(ToolCallRow.idempotency_key == idem_key))
        ).scalar_one_or_none()
        if existing and existing.status == "ok" and action.tool_name != "request_user_input":
            self.session.add(
                EventRow(
                    goal_id=goal_id,
                    kind="idempotent_hit",
                    message=f"Idempotent replay {existing.tool_name}",
                    payload={"tool": existing.tool_name, "tool_call_id": existing.id},
                )
            )
            await self.session.flush()
            return {"ok": True, "idempotent_replay": True, "result": existing.result, "tool_call_id": existing.id}

        if existing:
            # Previous failures and completed prompts must never be replayed as successful executions.
            from uuid import uuid4
            idem_key = uuid4().hex
        started = time.perf_counter()
        result = await self._dispatch(goal_id, action, args)
        result["duration_ms"] = int((time.perf_counter() - started) * 1000)
        row = ToolCallRow(
            goal_id=goal_id,
            run_id=run_id,
            tool_name=str(action.tool_name or action.action_type),
            arguments=args,
            result=result,
            status="ok" if result.get("ok", True) else "error",
            risk_level=str(policy.risk_level.value if isinstance(policy.risk_level, RiskLevel) else policy.risk_level),
            idempotency_key=idem_key,
        )
        self.session.add(row)
        self.session.add(
            EventRow(
                goal_id=goal_id,
                kind="tool_call",
                message=f"Executed {row.tool_name}",
                payload={"tool": row.tool_name, "ok": result.get("ok", True)},
            )
        )
        await self.session.flush()
        result["tool_call_id"] = row.id
        result["policy"] = policy.model_dump()
        return result

    async def create_approval(
        self,
        goal_id: str,
        action: AgentAction,
        policy: PolicyResult,
        run_id: str | None = None,
    ) -> ApprovalRow:
        tool = str(action.tool_name or action.action_type)
        args = dict(action.arguments or {})
        args["approval_source"] = (getattr(action, "approval_source", None) or "builtin").strip().lower()
        human_reason = _human_approval_reason(tool, args, action.reason)
        row = ApprovalRow(
            goal_id=goal_id,
            task_id=action.task_id,
            run_id=run_id,
            tool_name=tool,
            arguments=args,
            risk_level=str(policy.risk_level.value if isinstance(policy.risk_level, RiskLevel) else policy.risk_level),
            reason=human_reason,
            status=ApprovalStatus.PENDING.value,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        )
        self.session.add(row)
        self.session.add(
            EventRow(
                goal_id=goal_id,
                kind="approval_requested",
                message=human_reason,
                payload={"approval_id": None, "tool_name": tool},
            )
        )
        await self.session.flush()
        return row

    async def _dispatch(self, goal_id: str, action: AgentAction, args: dict[str, Any]) -> dict[str, Any]:
        tool = str(action.tool_name or "")
        at = getattr(action.action_type, "value", action.action_type)

        if tool == "request_user_input":
            from goalos.life_goals.harness import pause_agent
            from uuid import uuid4
            return pause_agent(await self.session.get(GoalRow, goal_id), args, action.tool_call_id or uuid4().hex)

        if at == "SEARCH" or tool == "search.web":
            data = self.researcher.search(args.get("query", action.reason))
            mem = MemoryService(self.session)
            await mem.write(goal_id, "episodic", data["summary"], source="search.web", importance=0.6)
            self.session.add(
                EvidenceRow(
                    goal_id=goal_id,
                    task_id=action.task_id,
                    kind="research",
                    content=data["summary"],
                    source_url=(data["citations"][0]["url"] if data["citations"] else None),
                )
            )
            notes_path = "research/notes.md"
            existing = self.workspace.read(goal_id, notes_path)
            content = (existing.get("content") or "") + f"\n\n## {args.get('query')}\n{data['summary']}\n"
            await self.workspace.write_isolated(goal_id, notes_path, content, source="researcher")
            return {"ok": True, "data": data}

        if at == "WRITE_WORKSPACE" or tool == "workspace.write":
            meta = await self.workspace.write_isolated(goal_id, args["path"], args.get("content", ""), source="agent")
            return {"ok": True, "data": meta}

        if at == "READ_WORKSPACE" or tool == "workspace.read":
            return {"ok": True, "data": self.workspace.read(goal_id, args.get("path", "."))}

        if tool == "workspace.list":
            return {"ok": True, "data": {"files": self.workspace.list_files(goal_id, args.get("path", "."))}}

        if at == "EXECUTE_SANDBOX" or tool == "sandbox.exec":
            sid = self._sandbox_by_goal.get(goal_id)
            if not sid:
                session = self.sandbox.create(self.workspace.ensure(goal_id) / "code")
                sid = session.id
                self._sandbox_by_goal[goal_id] = sid
            result = await self.sandbox.exec(
                sid,
                args.get("command", "echo ok"),
                timeout_seconds=int(args.get("timeout_seconds", 60)),
                network_enabled=bool(args.get("network_enabled", False)),
            )
            self.session.add(
                EvidenceRow(
                    goal_id=goal_id,
                    task_id=action.task_id,
                    kind="sandbox",
                    content=f"cmd={result.command}; exit={result.exit_code}; out={result.stdout[:500]}",
                )
            )
            return {"ok": result.exit_code == 0, "data": result.__dict__}

        if at == "CREATE_ARTIFACT" or tool == "artifact.create":
            meta = await self.workspace.write_isolated(goal_id, args["path"], args.get("content", ""), source="artifact")
            art = ArtifactRow(
                goal_id=goal_id,
                name=args.get("name", args["path"]),
                path=args["path"],
                version=1,
                status="READY",
                source="agent",
                verified=False,
                metadata_json=meta,
            )
            self.session.add(art)
            self.session.add(
                EvidenceRow(
                    goal_id=goal_id,
                    task_id=action.task_id,
                    kind="artifact",
                    content=f"Created artifact {art.name}",
                )
            )
            await self.session.flush()
            return {"ok": True, "data": {"artifact_id": art.id, "name": art.name, "path": art.path}}

        if at == "UPDATE_TASK" or tool == "task.update":
            task_id = args.get("task_id") or action.task_id
            task = await self.session.get(TaskRow, task_id)
            if not task:
                return {"ok": False, "error": f"task not found: {task_id}"}
            task.status = args.get("status", task.status)
            if args.get("result_summary"):
                task.result_summary = args["result_summary"]
            await self.session.flush()
            return {"ok": True, "data": {"task_id": task.id, "status": task.status}}

        if tool == "memory.write":
            mem = MemoryService(self.session)
            row = await mem.write(
                goal_id,
                args.get("layer", "semantic"),
                args.get("content", ""),
                source=args.get("source"),
                importance=float(args.get("importance", 0.5)),
            )
            return {"ok": True, "data": {"memory_id": row.id}}

        if at == "DELEGATE_AGENT":
            out = await self.multi.handoff(args.get("agent_name") or action.agent_name or "researcher", args)
            return {"ok": "error" not in out, "data": out}

        if tool == "network.request":
            return {"ok": False, "error": "network.request blocked or requires explicit critical scope"}

        if tool.startswith("mcp."):
            from goalos.governance.mcp_gateway import mcp_gateway

            return await mcp_gateway.call(tool, args)

        return {"ok": False, "error": f"unsupported tool/action: {tool or at}"}

    @staticmethod
    def _idempotency_key(goal_id: str, tool_name: str, args: dict[str, Any]) -> str:
        raw = json.dumps({"g": goal_id, "t": tool_name, "a": args}, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _human_approval_reason(tool: str, args: dict[str, Any], action_reason: str | None) -> str:
    """生成用户可读的审批原因（非 Casbin 内部术语）。"""
    cmd = str(args.get("command") or args.get("cmd") or "").strip()
    path = str(args.get("path") or "").strip()
    query = str(args.get("query") or "").strip()
    if tool in ("sandbox.exec", "EXECUTE_SANDBOX") or tool.startswith("EXECUTE_"):
        detail = f"将在隔离沙箱中执行命令：{cmd}" if cmd else "将在隔离沙箱中执行命令"
        why = (action_reason or "").strip() or "推进任务时需要运行代码/命令"
        return f"{why}。{detail}。该操作可能影响运行环境，需你确认是否批准。"
    if tool == "network.request":
        return f"Agent 申请发起外网请求（{query or path or '未注明目标'}）。外网访问属于高风险，需你确认是否批准。"
    why = (action_reason or "").strip() or f"Agent 申请执行工具「{tool}」"
    return f"{why}。该操作被策略标记为需人工确认，请批准或拒绝。"


def _human_approval_reason(tool: str, args: dict[str, Any], action_reason: str | None) -> str:
    """生成用户可读的审批原因（非 Casbin 内部术语）。"""
    cmd = str(args.get("command") or args.get("cmd") or "").strip()
    path = str(args.get("path") or "").strip()
    query = str(args.get("query") or "").strip()
    if tool in ("sandbox.exec", "EXECUTE_SANDBOX") or tool.startswith("EXECUTE_"):
        detail = f"将在隔离沙箱中执行命令：{cmd}" if cmd else "将在隔离沙箱中执行命令"
        why = (action_reason or "").strip() or "推进任务时需要运行代码/命令"
        return f"{why}。{detail}。该操作可能影响运行环境，需你确认是否批准。"
    if tool == "network.request":
        return f"Agent 申请发起外网请求（{query or path or '未注明目标'}）。外网访问属于高风险，需你确认是否批准。"
    why = (action_reason or "").strip() or f"Agent 申请执行工具「{tool}」"
    return f"{why}。该操作被策略标记为需人工确认，请批准或拒绝。"
