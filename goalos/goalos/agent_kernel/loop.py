from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from goalos.agents.multi import MultiAgentOrchestrator
from goalos.agents.planner import PlannerAgent
from goalos.agents.verifier import VerificationAgent
from goalos.config import settings
from goalos.db.models import (
    ApprovalRow,
    ArtifactRow,
    EvidenceRow,
    EventRow,
    GoalRow,
    MilestoneRow,
    RunRow,
    TaskRow,
    ToolCallRow,
)
from goalos.governance.gateway import ToolGateway
from goalos.memory.service import MemoryService
from goalos.model_adapters import get_adapter
from goalos.observability.trace import get_traces
from goalos.schemas.enums import ActionType, ApprovalStatus, GoalStatus, RiskLevel, RunStatus, TaskStatus
from goalos.schemas.models import AgentAction
from goalos.util.time import is_expired, utcnow
from goalos.workspace.service import WorkspaceService

_PLACEHOLDER_TITLES = {"", "new task", "task", "untitled", "新任务"}


def _is_real_task(task: dict[str, Any] | TaskRow) -> bool:
    title = (task.get("title") if isinstance(task, dict) else task.title) or ""
    return str(title).strip().lower() not in _PLACEHOLDER_TITLES


class AgentRuntime:
    """Goal-driven ReAct loop with policy checks, HITL, persistence, and verification."""

    def __init__(self, session: AsyncSession):
        self.session = session
        self.adapter = get_adapter()
        self.workspace = WorkspaceService()
        self.multi = MultiAgentOrchestrator()
        self.gateway = ToolGateway(session, multi=self.multi, workspace=self.workspace)
        self.planner = PlannerAgent()
        self.verifier = VerificationAgent()

    async def run_goal(self, goal_id: str, max_steps: int | None = None) -> dict[str, Any]:
        goal = await self.session.get(GoalRow, goal_id)
        if not goal:
            raise ValueError(f"goal not found: {goal_id}")

        if goal.status in (GoalStatus.COMPLETED.value, GoalStatus.CANCELLED.value):
            return {"goal_id": goal_id, "status": goal.status, "message": "goal already terminal"}

        if goal.clarifying_questions and goal.status == GoalStatus.WAITING_USER.value:
            return {"goal_id": goal_id, "status": goal.status, "clarifying_questions": goal.clarifying_questions}

        # 清理历史 LLM 产生的空标题占位任务，避免进度被稀释
        for junk in (
            await self.session.execute(select(TaskRow).where(TaskRow.goal_id == goal_id))
        ).scalars().all():
            if not _is_real_task(junk) and junk.status not in (
                TaskStatus.SUCCEEDED.value,
                TaskStatus.CANCELLED.value,
                TaskStatus.SKIPPED.value,
            ):
                junk.status = TaskStatus.SKIPPED.value
                junk.result_summary = "自动跳过无效占位任务"

        prior = (
            await self.session.execute(
                select(RunRow).where(RunRow.goal_id == goal_id).order_by(RunRow.created_at.desc())
            )
        ).scalars().first()
        resumed_from = None
        if prior and prior.checkpoint:
            resumed_from = {
                "run_id": prior.id,
                "status": prior.status,
                "step": prior.checkpoint.get("step"),
                "trace_id": prior.checkpoint.get("trace_id"),
            }

        goal.status = GoalStatus.ACTIVE.value
        run = RunRow(goal_id=goal_id, status=RunStatus.RUNNING.value, agent_name="goal_manager", steps=[])
        self.session.add(run)
        await self.session.flush()

        traces = get_traces()
        trace_id = traces.start_trace(goal_id, run.id, "goal_manager")
        run_id = run.id
        run.checkpoint = {"trace_id": trace_id, "resumed_from": resumed_from}
        await self.session.commit()
        try:
            async with asyncio.timeout(240):
                result = await self._steps(goal, run, trace_id, max_steps)
            traces.finish(trace_id, run.status)
            return result
        except (Exception, asyncio.CancelledError) as exc:
            from goalos.observability.execution import public_error
            code, error = public_error(exc)
            traces.finish(trace_id, "CANCELLED" if code == "cancelled" else "FAILED", code)
            await self.session.rollback()
            current = await self.session.get(GoalRow, goal_id)
            failed = await self.session.get(RunRow, run_id)
            if failed:
                failed.status = "CANCELLED" if code == "cancelled" else "FAILED"
                failed.error = error
            if current and current.status in {"ACTIVE", "VERIFYING"}:
                current.status = "PAUSED" if code == "cancelled" else "FAILED"
                current.open_items = [error]
            for task in (await self.session.execute(select(TaskRow).where(
                TaskRow.goal_id == goal_id, TaskRow.lease_owner == run_id, TaskRow.status == "RUNNING"
            ))).scalars():
                task.status, task.result_summary = "FAILED", error
                task.lease_owner = task.lease_expires_at = None
            await self.session.commit()
            from goalos.queue.redis_streams import STREAM_TASK_RETRY, redis_queue
            redis_queue.enqueue_task(goal_id, goal_id, stream=STREAM_TASK_RETRY)
            raise

    async def _steps(self, goal, run, trace_id, max_steps):
        goal_id = goal.id
        max_steps = max_steps or settings.max_loop_steps
        steps: list[dict[str, Any]] = []

        for step_idx in range(max_steps):
            if goal.tokens_used >= goal.token_budget:
                goal.status = GoalStatus.BLOCKED.value
                goal.open_items = list(goal.open_items or []) + ["token budget exhausted"]
                break

            snapshot = await self._snapshot(goal)
            if snapshot["pending_approvals"]:
                goal.status = GoalStatus.WAITING_APPROVAL.value
                run.status = RunStatus.WAITING_APPROVAL.value
                steps.append({"step": step_idx, "state": "WAIT_APPROVAL", "pending": snapshot["pending_approvals"]})
                break

            phase = "plan" if not snapshot["tasks"] else "execute"
            context = {
                "phase": phase,
                "goal": self._goal_dict(goal),
                "tasks": snapshot["tasks"],
                "artifacts": snapshot["artifacts"],
                "evidence": snapshot["evidence"],
                "tool_calls": snapshot["tool_calls"],
                "pending_approvals": snapshot["pending_approvals"],
                "memory": snapshot["memory"],
                "step": step_idx,
            }
            action = await self.adapter.decide_action(context)
            get_traces().add_span(goal_id, trace_id, "agent", "decide", action.model_dump())
            goal.tokens_used += 200

            step_record = await self._handle_action(goal, run, action, trace_id)
            steps.append(step_record)
            run.steps = list(steps)
            run.checkpoint = {
                "trace_id": trace_id,
                "step": step_idx,
                "action": action.model_dump(),
                "at": datetime.now(timezone.utc).isoformat(),
                "resumed_from": (run.checkpoint or {}).get("resumed_from"),
            }
            await self.session.commit()
            goal = await self.session.get(GoalRow, goal_id)
            run = await self.session.get(RunRow, run.id)
            if not goal or not run:
                break
            result = step_record.get("result")
            if isinstance(result, dict) and result.get("ok") is False and not step_record.get("pause"):
                run.status, run.error = "FAILED", "工具调用失败，请检查工具状态和权限。"
                goal.status, goal.open_items = "FAILED", [run.error]
                if action.task_id:
                    failed = await self.session.get(TaskRow, action.task_id)
                    if failed and failed.goal_id == goal.id:
                        failed.status, failed.result_summary = "FAILED", run.error
                        failed.lease_owner = failed.lease_expires_at = None
                break
            await self.session.flush()

            if step_record.get("pause"):
                break
            if step_record.get("completed"):
                break
            if goal.status in (
                GoalStatus.WAITING_APPROVAL.value,
                GoalStatus.WAITING_USER.value,
                GoalStatus.PAUSED.value,
                GoalStatus.COMPLETED.value,
                GoalStatus.BLOCKED.value,
            ):
                break

        if goal.status == GoalStatus.ACTIVE.value:
            # auto progress calc（忽略无标题占位任务）
            tasks = snapshot["tasks"] if steps else (await self._snapshot(goal))["tasks"]
            real = [t for t in tasks if _is_real_task(t)]
            done = sum(1 for t in real if t.get("status") == TaskStatus.SUCCEEDED.value)
            goal.progress = round(done / max(1, len(real)), 3) if real else goal.progress

        if run.status == RunStatus.RUNNING.value:
            if goal.status == "COMPLETED":
                run.status = "SUCCEEDED"
            elif goal.status in {"WAITING_APPROVAL", "WAITING_USER", "PAUSED"}:
                run.status = goal.status
            elif goal.status == "ACTIVE" and steps and steps[-1].get("soft"):
                run.status = "PAUSED"
            else:
                run.status, run.error = "FAILED", "本轮已达到执行上限，尚未通过验收。"
                goal.status, goal.open_items = "BLOCKED", [run.error]
        await self.session.commit()
        return {
            "goal_id": goal_id,
            "run_id": run.id,
            "status": goal.status,
            "steps": steps,
            "progress": goal.progress,
            "trace_id": trace_id,
        }

    async def resume_after_approval(self, goal_id: str, approval_id: str) -> dict[str, Any]:
        approval = await self.session.get(ApprovalRow, approval_id)
        if not approval or approval.goal_id != goal_id:
            raise ValueError("approval not found")
        if approval.status not in (
            ApprovalStatus.APPROVED.value,
            ApprovalStatus.EDITED_AND_APPROVED.value,
        ):
            raise ValueError("approval not approved")
        if is_expired(approval.expires_at):
            approval.status = ApprovalStatus.EXPIRED.value
            await self.session.commit()
            raise ValueError("approval expired; cannot execute")

        args = dict(approval.arguments or {})
        if approval.edited_arguments:
            args.update(approval.edited_arguments)
        args.pop("approval_source", None)

        action = AgentAction(
            action_type=ActionType.TOOL_CALL,
            reason=approval.reason,
            task_id=approval.task_id,
            tool_name=approval.tool_name,
            arguments=args,
            risk_level=RiskLevel(approval.risk_level) if approval.risk_level in RiskLevel._value2member_map_ else RiskLevel.HIGH,
            requires_approval=False,
        )
        result = await self.gateway.execute(
            goal_id,
            action,
            run_id=approval.run_id,
            authorization_scope=["read", "write_workspace", "sandbox_low", "critical"],
            approved=True,
            modified_arguments=approval.edited_arguments,
        )
        # mark related task progress
        if action.task_id and result.get("ok"):
            task = await self.session.get(TaskRow, action.task_id)
            if task and task.status not in (TaskStatus.SUCCEEDED.value,):
                if action.tool_name == "sandbox.exec":
                    task.status = TaskStatus.SUCCEEDED.value
                    task.result_summary = "Sandbox execution approved and succeeded"
        goal = await self.session.get(GoalRow, goal_id)
        if goal and goal.status == GoalStatus.WAITING_APPROVAL.value:
            goal.status = GoalStatus.ACTIVE.value
        await self.session.commit()
        # continue loop
        return await self.run_goal(goal_id)

    async def _handle_action(self, goal: GoalRow, run: RunRow, action: AgentAction, trace_id: str) -> dict[str, Any]:
        at = getattr(action.action_type, "value", action.action_type)
        mem = MemoryService(self.session)

        if at == "REPLAN" or at == ActionType.REPLAN.value:
            plan = self.planner.plan(self._goal_dict(goal))
            await self._apply_plan(goal.id, plan)
            await mem.write(goal.id, "procedural", "Applied planner milestone/task template", source="planner", importance=0.7)
            get_traces().add_span(goal.id, trace_id, "agent", "replan", plan)
            self.session.add(EventRow(goal_id=goal.id, kind="replan", message="Plan generated", payload=plan))
            return {"state": "REFLECT", "action": at, "plan_tasks": len(plan["tasks"])}

        if at == "PAUSE_GOAL":
            snap = await self._snapshot(goal)
            if snap["pending_approvals"]:
                goal.status = GoalStatus.WAITING_APPROVAL.value
                return {"state": "PAUSE", "action": at, "pause": True}
            # 模型软暂停：停止本轮循环但保持 ACTIVE，避免「一点启动就变已暂停」；
            # 仅当明确 force/user_requested 时才写入 PAUSED（用户点暂停走 API）。
            force = bool((action.arguments or {}).get("force") or (action.arguments or {}).get("user_requested"))
            if force:
                goal.status = GoalStatus.PAUSED.value
                return {"state": "PAUSE", "action": at, "pause": True}
            if goal.status != GoalStatus.WAITING_APPROVAL.value:
                goal.status = GoalStatus.ACTIVE.value
            return {"state": "IDLE", "action": at, "pause": True, "soft": True}

        if at == "REQUEST_USER_INPUT":
            action = action.model_copy(update={"tool_name": "request_user_input"})

        if at == "RUN_VERIFIER" or at == ActionType.RUN_VERIFIER.value:
            goal.status = GoalStatus.VERIFYING.value
            snapshot = await self._snapshot(goal)
            result = self.verifier.verify(snapshot)
            get_traces().add_span(goal.id, trace_id, "verifier", "verify", result.model_dump())
            self.session.add(
                EvidenceRow(goal_id=goal.id, kind="verification", content=result.summary)
            )
            if result.passed:
                # mark remaining verifier task succeeded
                for t in (
                    await self.session.execute(select(TaskRow).where(TaskRow.goal_id == goal.id))
                ).scalars().all():
                    if t.required_agent == "verifier" and t.status != TaskStatus.SUCCEEDED.value:
                        t.status = TaskStatus.SUCCEEDED.value
                        t.result_summary = "Verification passed"
                for art in (
                    await self.session.execute(select(ArtifactRow).where(ArtifactRow.goal_id == goal.id))
                ).scalars().all():
                    art.verified = True
                    art.status = "VERIFIED"
                goal.status = GoalStatus.COMPLETED.value
                goal.progress = 1.0
                goal.completed_evidence = [e["content"] for e in snapshot["evidence"][:20]]
                return {"state": "COMPLETE", "action": at, "completed": True, "verification": result.model_dump()}
            goal.status = GoalStatus.ACTIVE.value
            goal.open_items = result.issues
            return {"state": "CONTINUE", "action": at, "verification": result.model_dump()}

        if at == "COMPLETE_GOAL":
            snapshot = await self._snapshot(goal)
            result = self.verifier.verify(snapshot)
            if not result.passed:
                return {"state": "REFLECT", "action": at, "verification": result.model_dump(), "error": "verifier rejected"}
            goal.status = GoalStatus.COMPLETED.value
            goal.progress = 1.0
            return {"state": "COMPLETE", "action": at, "completed": True, "verification": result.model_dump()}

        if at == "CREATE_TASK":
            title = str(action.arguments.get("title") or "").strip()
            if not title or title.lower() in {"new task", "task", "untitled", "新任务"}:
                return {"state": "REFLECT", "action": at, "error": "忽略无标题占位任务"}
            task = TaskRow(
                goal_id=goal.id,
                title=title,
                description=action.arguments.get("description"),
                status=TaskStatus.READY.value,
                required_agent=action.arguments.get("required_agent"),
                acceptance_criteria=action.arguments.get("acceptance_criteria", []),
                risk_level=str(action.arguments.get("risk_level") or "low"),
            )
            self.session.add(task)
            await self.session.flush()
            return {"state": "UPDATE_STATE", "action": at, "task_id": task.id}

        if at == "DELEGATE_AGENT":
            out = await self.multi.handoff(action.agent_name or action.arguments.get("agent_name", "researcher"), action.arguments)
            get_traces().add_span(goal.id, trace_id, "agent", "handoff", out)
            return {"state": "CAPTURE_RESULT", "action": at, "result": out}

        if at == "READ_CONTEXT":
            snapshot = await self._snapshot(goal)
            return {"state": "OBSERVE", "action": at, "result": {"task_count": len(snapshot["tasks"])}}

        # tool-bearing actions
        if action.task_id:
            task = await self.session.get(TaskRow, action.task_id)
            if not task or task.goal_id != goal.id:
                raise ValueError("子任务不存在或不属于当前目标")
            if task.status in (TaskStatus.PENDING.value, TaskStatus.READY.value):
                task.status = TaskStatus.RUNNING.value
                task.lease_owner = run.id
                task.lease_expires_at = utcnow() + timedelta(minutes=5)

        if action.task_id and (action.approval_source or "builtin") != "chat":
            linked = await self.session.get(TaskRow, action.task_id)
            if linked and linked.idempotency_key == "approval:chat":
                action.approval_source = "chat"
        result = await self.gateway.execute(
            goal.id,
            action,
            run_id=run.id,
            authorization_scope=list(goal.authorization_scope or []),
        )
        if action.task_id and task and task.goal_id == goal.id and task.required_tools and not result.get("needs_approval"):
            self.session.add(EventRow(goal_id=goal.id, kind="tool_eval", message="planned tool",
                payload={"trace_id": trace_id, "correct": action.tool_name in task.required_tools}))
        get_traces().add_span(goal.id, trace_id, "tool", str(action.tool_name or at), result)

        if result.get("waiting_user"):
            if action.task_id and task:
                task.status = "WAITING_USER"
                task.lease_owner = task.lease_expires_at = None
            return {"state":"WAITING_USER", "action": at, "pause":True, "result": result}

        if result.get("needs_approval"):
            goal.status = GoalStatus.WAITING_APPROVAL.value
            run.status = RunStatus.WAITING_APPROVAL.value
            if action.task_id:
                task = await self.session.get(TaskRow, action.task_id)
                if task:
                    task.status = TaskStatus.WAITING_APPROVAL.value
            return {"state": "WAIT_APPROVAL", "action": at, "pause": True, "result": result}

        # auto-complete research tasks after search
        if result.get("ok") and action.task_id and at in ("SEARCH", "CREATE_ARTIFACT"):
            task = await self.session.get(TaskRow, action.task_id)
            if task and at == "SEARCH":
                task.status = TaskStatus.SUCCEEDED.value
                task.result_summary = "Research completed with citations"
            if task and at == "CREATE_ARTIFACT" and "architecture" in str(action.arguments.get("name", "")).lower():
                # leave sandbox task for later; mark implementation partially
                if task.required_agent == "executor" and "Loop" in task.title:
                    task.status = TaskStatus.SUCCEEDED.value
                    task.result_summary = "Architecture and loop design artifact created"

        if result.get("ok") and at == "UPDATE_TASK":
            pass

        await mem.write(
            goal.id,
            "working",
            f"Step action={at} ok={result.get('ok')} reason={action.reason}",
            source="loop",
            importance=0.4,
        )
        return {"state": "CAPTURE_RESULT", "action": at, "result": result}

    async def _apply_plan(self, goal_id: str, plan: dict[str, Any]) -> None:
        existing = (
            await self.session.execute(select(TaskRow).where(TaskRow.goal_id == goal_id))
        ).scalars().all()
        if existing:
            return
        ms_ids: list[str] = []
        for m in plan["milestones"]:
            row = MilestoneRow(
                goal_id=goal_id,
                title=m["title"],
                description=m.get("description"),
                order_index=m.get("order_index", 0),
                status=TaskStatus.PENDING.value,
                acceptance_criteria=m.get("acceptance_criteria", []),
            )
            self.session.add(row)
            await self.session.flush()
            ms_ids.append(row.id)
        for t in plan["tasks"]:
            idx = t.get("milestone_index", 0)
            row = TaskRow(
                goal_id=goal_id,
                milestone_id=ms_ids[idx] if idx < len(ms_ids) else None,
                title=t["title"],
                description=t.get("description"),
                status=TaskStatus.READY.value,
                priority=t.get("priority", 0),
                required_agent=t.get("required_agent"),
                required_tools=t.get("required_tools", []),
                acceptance_criteria=t.get("acceptance_criteria", []),
                risk_level=t.get("risk_level", "low"),
            )
            self.session.add(row)
        await self.session.flush()

    async def _snapshot(self, goal: GoalRow) -> dict[str, Any]:
        tasks = (
            await self.session.execute(select(TaskRow).where(TaskRow.goal_id == goal.id))
        ).scalars().all()
        arts = (
            await self.session.execute(select(ArtifactRow).where(ArtifactRow.goal_id == goal.id))
        ).scalars().all()
        evidence = (
            await self.session.execute(select(EvidenceRow).where(EvidenceRow.goal_id == goal.id))
        ).scalars().all()
        approvals = (
            await self.session.execute(
                select(ApprovalRow).where(
                    ApprovalRow.goal_id == goal.id,
                    ApprovalRow.status == ApprovalStatus.PENDING.value,
                )
            )
        ).scalars().all()
        approvals_history = (
            await self.session.execute(select(ApprovalRow).where(ApprovalRow.goal_id == goal.id))
        ).scalars().all()
        tool_calls = (
            await self.session.execute(select(ToolCallRow).where(ToolCallRow.goal_id == goal.id))
        ).scalars().all()
        runs = (
            await self.session.execute(select(RunRow).where(RunRow.goal_id == goal.id))
        ).scalars().all()
        mem = MemoryService(self.session)
        memory = await mem.context_bundle(goal.id, goal.title)
        return {
            "goal": self._goal_dict(goal),
            "tasks": [
                {
                    "id": t.id,
                    "title": t.title,
                    "status": t.status,
                    "required_agent": t.required_agent,
                    "required_tools": t.required_tools,
                    "acceptance_criteria": t.acceptance_criteria,
                }
                for t in tasks
            ],
            "artifacts": [{"id": a.id, "name": a.name, "path": a.path, "verified": a.verified} for a in arts],
            "evidence": [{"id": e.id, "kind": e.kind, "content": e.content} for e in evidence],
            "pending_approvals": [{"id": a.id, "tool_name": a.tool_name} for a in approvals],
            "approvals_history": [{"id": a.id, "status": a.status, "tool_name": a.tool_name} for a in approvals_history],
            "tool_calls": [{"tool_name": t.tool_name, "status": t.status} for t in tool_calls],
            "runs": [{"id": r.id, "status": r.status, "agent_name": r.agent_name} for r in runs],
            "open_user_blocks": list(goal.clarifying_questions or []) if goal.status == GoalStatus.WAITING_USER.value else [],
            "memory": memory,
        }

    @staticmethod
    def _goal_dict(goal: GoalRow) -> dict[str, Any]:
        return {
            "id": goal.id,
            "kind": getattr(goal, "kind", None),
            "life_config": getattr(goal, "life_config", None) or {},
            "title": goal.title,
            "description": goal.description,
            "status": goal.status,
            "deliverables": goal.deliverables,
            "acceptance_criteria": goal.acceptance_criteria,
            "constraints": goal.constraints,
            "progress": goal.progress,
        }
