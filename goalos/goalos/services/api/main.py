from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

import uvicorn
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from goalos.agent_kernel.loop import AgentRuntime
from goalos.config import ROOT, settings
from goalos.db.base import get_session, init_db
from goalos.db.models import (
    ApprovalRow,
    ArtifactRow,
    EvidenceRow,
    EventRow,
    GoalRow,
    MemoryRow,
    MilestoneRow,
    RunRow,
    TaskRow,
    UserRow,
    WorkspaceRow,
)
from goalos.auth.jwt_auth import create_access_token, get_current_user, hash_password, verify_password
from goalos.governance.registry import default_registry
from goalos.memory.service import MemoryService
from goalos.model_adapters import get_adapter
from goalos.observability.trace import traces
from goalos.schemas.enums import ApprovalStatus, GoalStatus, TaskStatus
from goalos.schemas.models import (
    ApprovalDecision,
    ApprovalOut,
    ArtifactOut,
    EvidenceOut,
    EventOut,
    GoalCreate,
    GoalOut,
    GoalUpdate,
    MemoryCreate,
    MemoryOut,
    MilestoneOut,
    RunOut,
    TaskCreate,
    TaskOut,
)
from goalos.services.temporal_client import start_goal_workflow
from goalos.util.time import is_expired
from goalos.workspace.service import WorkspaceService
from pydantic import BaseModel, Field


class AuthRegister(BaseModel):
    email: str
    password: str = Field(min_length=4)
    name: str = "User"


class AuthLogin(BaseModel):
    email: str
    password: str


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    from goalos.auth.jwt_auth import hash_password
    from goalos.db.base import SessionLocal
    from goalos.governance.mcp_gateway import mcp_gateway
    from goalos.governance.registry import default_registry
    from goalos.queue import redis_queue

    redis_queue.connect()
    await mcp_gateway.discover_and_register(default_registry())

    async with SessionLocal() as session:
        existing = (await session.execute(select(UserRow).where(UserRow.id == "usr_demo"))).scalar_one_or_none()
        if not existing:
            session.add(
                UserRow(
                    id="usr_demo",
                    email="demo@goalos.local",
                    name="Demo User",
                    password_hash=hash_password("demo"),
                )
            )
            await session.commit()
    yield
    from goalos.observability.trace import traces

    traces.flush()


app = FastAPI(title="GoalOS API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Legacy static console kept as API fallback; primary UI is Next.js on :3000
WEB_DIR = ROOT / "apps" / "web-legacy"
if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/")
async def web_index() -> FileResponse:
    index = WEB_DIR / "index.html"
    if not index.exists():
        raise HTTPException(
            404,
            "Primary UI is Next.js at http://127.0.0.1:3000 — legacy apps/web-legacy missing",
        )
    return FileResponse(index)


def _goal_out(row: GoalRow) -> GoalOut:
    return GoalOut(
        id=row.id,
        title=row.title,
        description=row.description,
        status=GoalStatus(row.status),
        deadline=row.deadline,
        weekly_hours=row.weekly_hours,
        current_level=row.current_level or {},
        deliverables=row.deliverables or [],
        constraints=row.constraints or [],
        acceptance_criteria=row.acceptance_criteria or [],
        background=row.background,
        progress=row.progress,
        workspace_id=row.workspace_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
        completed_evidence=row.completed_evidence or [],
        open_items=row.open_items or [],
        token_budget=row.token_budget,
        tokens_used=row.tokens_used,
    )


@app.get("/health")
async def health() -> dict[str, Any]:
    from goalos.queue import redis_queue

    redis_ok = False
    try:
        client = redis_queue.connect()
        redis_ok = bool(client and client.ping())
    except Exception:  # noqa: BLE001
        redis_ok = False
    return {
        "status": "ok",
        "service": "goalos",
        "postgres": "configured",
        "redis": redis_ok,
        "sandbox": settings.sandbox_backend,
        "langfuse": settings.langfuse_enabled,
        "temporal": settings.temporal_enabled,
        "mcp": settings.mcp_enabled,
    }


@app.post("/api/auth/register")
async def auth_register(body: AuthRegister, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    existing = (await session.execute(select(UserRow).where(UserRow.email == body.email))).scalar_one_or_none()
    if existing:
        raise HTTPException(400, "email already registered")
    user = UserRow(email=body.email, name=body.name, password_hash=hash_password(body.password))
    session.add(user)
    await session.commit()
    await session.refresh(user)
    token = create_access_token(user.id, {"email": user.email})
    return {"access_token": token, "token_type": "bearer", "user_id": user.id, "email": user.email}


@app.post("/api/auth/login")
async def auth_login(body: AuthLogin, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    user = (await session.execute(select(UserRow).where(UserRow.email == body.email))).scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "invalid credentials")
    token = create_access_token(user.id, {"email": user.email})
    return {"access_token": token, "token_type": "bearer", "user_id": user.id, "email": user.email}


@app.get("/api/auth/me")
async def auth_me(user: UserRow | None = Depends(get_current_user)) -> dict[str, Any]:
    if not user:
        raise HTTPException(401, "unauthorized")
    return {"id": user.id, "email": user.email, "name": user.name}


@app.post("/api/goals", response_model=GoalOut)
async def create_goal(body: GoalCreate, session: AsyncSession = Depends(get_session)) -> GoalOut:
    adapter = get_adapter()
    parsed = await adapter.parse_goal(body.description)

    title = body.title or parsed.title
    deliverables = body.deliverables or parsed.deliverables
    constraints = body.constraints or parsed.constraints
    criteria = body.acceptance_criteria or parsed.acceptance_criteria
    clarifying = parsed.clarifying_questions

    ws_service = WorkspaceService()
    # temp id path then rename — use placeholder then update
    ws = WorkspaceRow(root_path="")
    session.add(ws)
    await session.flush()

    goal = GoalRow(
        title=title,
        description=body.description,
        status=GoalStatus.WAITING_USER.value if clarifying else GoalStatus.DRAFT.value,
        deadline=body.deadline or parsed.deadline,
        weekly_hours=body.weekly_hours if body.weekly_hours is not None else parsed.weekly_hours,
        current_level=body.current_level or parsed.current_level,
        deliverables=deliverables,
        constraints=constraints,
        acceptance_criteria=criteria,
        background=body.background or parsed.background,
        resources=body.resources,
        risk_level=body.risk_level.value,
        authorization_scope=body.authorization_scope,
        clarifying_questions=clarifying,
        workspace_id=ws.id,
        token_budget=settings.default_token_budget,
    )
    session.add(goal)
    await session.flush()

    root = ws_service.ensure(goal.id)
    ws.goal_id = goal.id
    ws.root_path = str(root)
    ws_service.write(
        goal.id,
        "inputs/goal.md",
        f"# {goal.title}\n\n{goal.description}\n",
        source="user",
    )
    session.add(EventRow(goal_id=goal.id, kind="goal_created", message="Goal created", payload={"title": goal.title}))
    await session.commit()
    await session.refresh(goal)
    return _goal_out(goal)


@app.get("/api/goals", response_model=list[GoalOut])
async def list_goals(session: AsyncSession = Depends(get_session)) -> list[GoalOut]:
    rows = (await session.execute(select(GoalRow).order_by(GoalRow.created_at.desc()))).scalars().all()
    return [_goal_out(r) for r in rows]


@app.get("/api/goals/{goal_id}", response_model=GoalOut)
async def get_goal(goal_id: str, session: AsyncSession = Depends(get_session)) -> GoalOut:
    row = await session.get(GoalRow, goal_id)
    if not row:
        raise HTTPException(404, "goal not found")
    return _goal_out(row)


@app.patch("/api/goals/{goal_id}", response_model=GoalOut)
async def update_goal(goal_id: str, body: GoalUpdate, session: AsyncSession = Depends(get_session)) -> GoalOut:
    row = await session.get(GoalRow, goal_id)
    if not row:
        raise HTTPException(404, "goal not found")
    data = body.model_dump(exclude_unset=True)
    if "status" in data and data["status"] is not None:
        data["status"] = data["status"].value if hasattr(data["status"], "value") else data["status"]
    for k, v in data.items():
        setattr(row, k, v)
    row.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(row)
    return _goal_out(row)


@app.post("/api/goals/{goal_id}/start")
async def start_goal(
    goal_id: str,
    use_temporal: bool = False,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    row = await session.get(GoalRow, goal_id)
    if not row:
        raise HTTPException(404, "goal not found")
    if row.clarifying_questions and row.status == GoalStatus.WAITING_USER.value:
        raise HTTPException(400, detail={"message": "goal waiting for user input", "questions": row.clarifying_questions})
    row.status = GoalStatus.ACTIVE.value
    await session.commit()

    if use_temporal or settings.temporal_enabled:
        wf = await start_goal_workflow(goal_id)
        if wf.get("started"):
            return {"status": "TEMPORAL_STARTED", **wf}

    runtime = AgentRuntime(session)
    return await runtime.run_goal(goal_id)


@app.post("/api/goals/{goal_id}/pause", response_model=GoalOut)
async def pause_goal(goal_id: str, session: AsyncSession = Depends(get_session)) -> GoalOut:
    row = await session.get(GoalRow, goal_id)
    if not row:
        raise HTTPException(404, "goal not found")
    row.status = GoalStatus.PAUSED.value
    await session.commit()
    await session.refresh(row)
    return _goal_out(row)


@app.post("/api/goals/{goal_id}/resume")
async def resume_goal(goal_id: str, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    row = await session.get(GoalRow, goal_id)
    if not row:
        raise HTTPException(404, "goal not found")
    if row.status == GoalStatus.WAITING_USER.value and row.clarifying_questions:
        row.clarifying_questions = []
    row.status = GoalStatus.ACTIVE.value
    await session.commit()
    runtime = AgentRuntime(session)
    return await runtime.run_goal(goal_id)


@app.post("/api/goals/{goal_id}/cancel", response_model=GoalOut)
async def cancel_goal(goal_id: str, session: AsyncSession = Depends(get_session)) -> GoalOut:
    row = await session.get(GoalRow, goal_id)
    if not row:
        raise HTTPException(404, "goal not found")
    row.status = GoalStatus.CANCELLED.value
    await session.commit()
    await session.refresh(row)
    return _goal_out(row)


@app.post("/api/goals/{goal_id}/answer")
async def answer_clarifications(
    goal_id: str,
    body: dict[str, Any],
    session: AsyncSession = Depends(get_session),
) -> GoalOut:
    row = await session.get(GoalRow, goal_id)
    if not row:
        raise HTTPException(404, "goal not found")
    answers = body.get("answers", {})
    if body.get("weekly_hours") is not None:
        row.weekly_hours = float(body["weekly_hours"])
    if body.get("deadline"):
        row.deadline = body["deadline"]
    note = body.get("note") or str(answers)
    row.background = (row.background or "") + f"\n\nUser answers: {note}"
    row.clarifying_questions = []
    row.status = GoalStatus.DRAFT.value
    await session.commit()
    await session.refresh(row)
    return _goal_out(row)


@app.get("/api/goals/{goal_id}/milestones", response_model=list[MilestoneOut])
async def list_milestones(goal_id: str, session: AsyncSession = Depends(get_session)) -> list[MilestoneOut]:
    rows = (
        await session.execute(select(MilestoneRow).where(MilestoneRow.goal_id == goal_id).order_by(MilestoneRow.order_index))
    ).scalars().all()
    return [
        MilestoneOut(
            id=r.id,
            goal_id=r.goal_id,
            title=r.title,
            description=r.description,
            order_index=r.order_index,
            status=TaskStatus(r.status) if r.status in TaskStatus._value2member_map_ else TaskStatus.PENDING,
            acceptance_criteria=r.acceptance_criteria or [],
        )
        for r in rows
    ]


@app.get("/api/goals/{goal_id}/tasks", response_model=list[TaskOut])
async def list_tasks(goal_id: str, session: AsyncSession = Depends(get_session)) -> list[TaskOut]:
    rows = (await session.execute(select(TaskRow).where(TaskRow.goal_id == goal_id))).scalars().all()
    return [
        TaskOut(
            id=r.id,
            goal_id=r.goal_id,
            milestone_id=r.milestone_id,
            title=r.title,
            description=r.description,
            status=TaskStatus(r.status),
            priority=r.priority,
            required_agent=r.required_agent,
            required_tools=r.required_tools or [],
            acceptance_criteria=r.acceptance_criteria or [],
            risk_level=r.risk_level,  # type: ignore[arg-type]
            depends_on=r.depends_on or [],
            result_summary=r.result_summary,
            retry_count=r.retry_count,
        )
        for r in rows
    ]


@app.post("/api/goals/{goal_id}/tasks", response_model=TaskOut)
async def create_task(goal_id: str, body: TaskCreate, session: AsyncSession = Depends(get_session)) -> TaskOut:
    if not await session.get(GoalRow, goal_id):
        raise HTTPException(404, "goal not found")
    row = TaskRow(
        goal_id=goal_id,
        milestone_id=body.milestone_id,
        title=body.title,
        description=body.description,
        status=TaskStatus.READY.value,
        priority=body.priority,
        required_agent=body.required_agent,
        required_tools=body.required_tools,
        acceptance_criteria=body.acceptance_criteria,
        risk_level=body.risk_level.value,
        depends_on=body.depends_on,
        estimated_minutes=body.estimated_minutes,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return TaskOut(
        id=row.id,
        goal_id=row.goal_id,
        milestone_id=row.milestone_id,
        title=row.title,
        description=row.description,
        status=TaskStatus(row.status),
        priority=row.priority,
        required_agent=row.required_agent,
        required_tools=row.required_tools or [],
        acceptance_criteria=row.acceptance_criteria or [],
        risk_level=row.risk_level,  # type: ignore[arg-type]
        depends_on=row.depends_on or [],
        result_summary=row.result_summary,
        retry_count=row.retry_count,
    )


@app.get("/api/goals/{goal_id}/runs", response_model=list[RunOut])
async def list_runs(goal_id: str, session: AsyncSession = Depends(get_session)) -> list[RunOut]:
    rows = (
        await session.execute(select(RunRow).where(RunRow.goal_id == goal_id).order_by(RunRow.created_at.desc()))
    ).scalars().all()
    return [
        RunOut(
            id=r.id,
            goal_id=r.goal_id,
            task_id=r.task_id,
            status=r.status,  # type: ignore[arg-type]
            agent_name=r.agent_name,
            steps=r.steps or [],
            error=r.error,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


@app.get("/api/approvals", response_model=list[ApprovalOut])
async def list_approvals(status: str | None = "PENDING", session: AsyncSession = Depends(get_session)) -> list[ApprovalOut]:
    stmt = select(ApprovalRow).order_by(ApprovalRow.created_at.desc())
    if status:
        stmt = stmt.where(ApprovalRow.status == status)
    rows = (await session.execute(stmt)).scalars().all()
    return [
        ApprovalOut(
            id=r.id,
            goal_id=r.goal_id,
            task_id=r.task_id,
            run_id=r.run_id,
            tool_name=r.tool_name,
            arguments=r.arguments or {},
            risk_level=r.risk_level,  # type: ignore[arg-type]
            reason=r.reason,
            status=ApprovalStatus(r.status),
            expires_at=r.expires_at,
            created_at=r.created_at,
            decided_at=r.decided_at,
            comment=r.comment,
        )
        for r in rows
    ]


@app.post("/api/approvals/{approval_id}/decide")
async def decide_approval(
    approval_id: str,
    body: ApprovalDecision,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    row = await session.get(ApprovalRow, approval_id)
    if not row:
        raise HTTPException(404, "approval not found")
    if row.status != ApprovalStatus.PENDING.value:
        raise HTTPException(400, "approval not pending")
    if is_expired(row.expires_at):
        row.status = ApprovalStatus.EXPIRED.value
        await session.commit()
        raise HTTPException(400, "approval expired")

    decision = body.decision
    if body.modified_arguments:
        row.edited_arguments = body.modified_arguments
        row.arguments = {**(row.arguments or {}), **body.modified_arguments}
        if decision in (ApprovalStatus.APPROVED, ApprovalStatus.EDITED_AND_APPROVED):
            decision = ApprovalStatus.EDITED_AND_APPROVED

    row.status = decision.value
    row.decided_at = datetime.now(timezone.utc)
    row.comment = body.comment
    await session.commit()

    if decision in (ApprovalStatus.APPROVED, ApprovalStatus.EDITED_AND_APPROVED):
        runtime = AgentRuntime(session)
        return await runtime.resume_after_approval(row.goal_id, row.id)

    goal = await session.get(GoalRow, row.goal_id)
    if goal:
        goal.status = GoalStatus.ACTIVE.value
        goal.open_items = list(goal.open_items or []) + [f"approval rejected: {row.tool_name}"]
        await session.commit()
    return {"approval_id": row.id, "status": row.status}


@app.post("/api/approvals/{approval_id}/approve")
async def approve_approval(
    approval_id: str,
    body: ApprovalDecision | None = None,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    payload = body or ApprovalDecision(decision=ApprovalStatus.APPROVED)
    payload.decision = ApprovalStatus.APPROVED
    return await decide_approval(approval_id, payload, session)


@app.post("/api/approvals/{approval_id}/reject")
async def reject_approval(
    approval_id: str,
    body: ApprovalDecision | None = None,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    payload = body or ApprovalDecision(decision=ApprovalStatus.REJECTED)
    payload.decision = ApprovalStatus.REJECTED
    return await decide_approval(approval_id, payload, session)


@app.post("/api/approvals/{approval_id}/edit-and-approve")
async def edit_and_approve(
    approval_id: str,
    body: ApprovalDecision,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    if not body.modified_arguments:
        raise HTTPException(400, "modified_arguments required")
    body.decision = ApprovalStatus.EDITED_AND_APPROVED
    return await decide_approval(approval_id, body, session)


@app.get("/api/goals/{goal_id}/memories", response_model=list[MemoryOut])
async def list_memories(goal_id: str, session: AsyncSession = Depends(get_session)) -> list[MemoryOut]:
    rows = (await session.execute(select(MemoryRow).where(MemoryRow.goal_id == goal_id))).scalars().all()
    return [
        MemoryOut(
            id=r.id,
            goal_id=r.goal_id,
            layer=r.layer,  # type: ignore[arg-type]
            content=r.content,
            source=r.source,
            importance=r.importance,
            metadata=r.metadata_json or {},
            created_at=r.created_at,
        )
        for r in rows
    ]


@app.post("/api/goals/{goal_id}/memories", response_model=MemoryOut)
async def create_memory(goal_id: str, body: MemoryCreate, session: AsyncSession = Depends(get_session)) -> MemoryOut:
    mem = MemoryService(session)
    row = await mem.write(goal_id, body.layer, body.content, body.source, body.importance, body.metadata)
    await session.commit()
    await session.refresh(row)
    return MemoryOut(
        id=row.id,
        goal_id=row.goal_id,
        layer=row.layer,  # type: ignore[arg-type]
        content=row.content,
        source=row.source,
        importance=row.importance,
        metadata=row.metadata_json or {},
        created_at=row.created_at,
    )


@app.get("/api/goals/{goal_id}/artifacts", response_model=list[ArtifactOut])
async def list_artifacts(goal_id: str, session: AsyncSession = Depends(get_session)) -> list[ArtifactOut]:
    rows = (await session.execute(select(ArtifactRow).where(ArtifactRow.goal_id == goal_id))).scalars().all()
    return [
        ArtifactOut(
            id=r.id,
            goal_id=r.goal_id,
            name=r.name,
            path=r.path,
            version=r.version,
            status=r.status,  # type: ignore[arg-type]
            source=r.source,
            verified=r.verified,
            metadata=r.metadata_json or {},
        )
        for r in rows
    ]


@app.get("/api/goals/{goal_id}/evidence", response_model=list[EvidenceOut])
async def list_evidence(goal_id: str, session: AsyncSession = Depends(get_session)) -> list[EvidenceOut]:
    rows = (await session.execute(select(EvidenceRow).where(EvidenceRow.goal_id == goal_id))).scalars().all()
    return [
        EvidenceOut(
            id=r.id,
            goal_id=r.goal_id,
            task_id=r.task_id,
            artifact_id=r.artifact_id,
            kind=r.kind,
            content=r.content,
            source_url=r.source_url,
            created_at=r.created_at,
        )
        for r in rows
    ]


@app.get("/api/goals/{goal_id}/events", response_model=list[EventOut])
async def list_events(goal_id: str, session: AsyncSession = Depends(get_session)) -> list[EventOut]:
    rows = (
        await session.execute(select(EventRow).where(EventRow.goal_id == goal_id).order_by(EventRow.created_at.desc()))
    ).scalars().all()
    return [
        EventOut(id=r.id, goal_id=r.goal_id, kind=r.kind, message=r.message, payload=r.payload or {}, created_at=r.created_at)
        for r in rows
    ]


@app.get("/api/goals/{goal_id}/workspace")
async def workspace_files(goal_id: str) -> dict[str, Any]:
    ws = WorkspaceService()
    return {"goal_id": goal_id, "files": ws.list_files(goal_id)}


@app.get("/api/goals/{goal_id}/workspace/file")
async def workspace_read(goal_id: str, path: str) -> dict[str, Any]:
    ws = WorkspaceService()
    try:
        return ws.read(goal_id, path)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/goals/{goal_id}/trace")
async def goal_trace(goal_id: str) -> dict[str, Any]:
    return traces.get_session(goal_id)


@app.get("/api/tools")
async def list_tools() -> list[dict[str, Any]]:
    reg = default_registry()
    return [
        {
            "name": t.name,
            "description": t.description,
            "schema": t.schema,
            "risk_level": t.risk_level.value,
            "side_effect": t.side_effect,
        }
        for t in reg.list_tools()
    ]


@app.post("/api/goals/{goal_id}/verify")
async def verify_goal(goal_id: str, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    runtime = AgentRuntime(session)
    goal = await session.get(GoalRow, goal_id)
    if not goal:
        raise HTTPException(404, "goal not found")
    snapshot = await runtime._snapshot(goal)
    result = runtime.verifier.verify(snapshot)
    return result.model_dump()


def run() -> None:
    uvicorn.run("goalos.services.api.main:app", host=settings.api_host, port=settings.api_port, reload=False)


if __name__ == "__main__":
    run()
