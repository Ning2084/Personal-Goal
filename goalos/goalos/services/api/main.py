from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import asyncio
import json
import logging
import re
from typing import Any
from uuid import uuid4

import uvicorn
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from sqlalchemy.orm.attributes import flag_modified
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import delete, func, select
from sqlalchemy.orm import load_only
from sqlalchemy.ext.asyncio import AsyncSession

from goalos.agent_kernel.loop import AgentRuntime
from goalos.config import ROOT, settings
from goalos.services.mailer import mail_enabled_for, smtp_configured
from goalos.db.base import get_session, init_db
from goalos.db.models import (
    ApprovalRow,
    ArtifactRow,
    ChatMessageRow,
    EvidenceRow,
    EventRow,
    GoalRow,
    LifeResultRow,
    MemoryRow,
    MilestoneRow,
    RunRow,
    TaskRow,
    ToolCallRow,
    UserRow,
    WorkspaceRow,
)
from goalos.auth.jwt_auth import (
    create_access_token,
    get_current_user,
    hash_password,
    require_user,
    verify_password,
)
from goalos.governance.registry import default_registry
from goalos.memory.service import MemoryService
from goalos.model_adapters import get_adapter
from goalos.observability.trace import get_traces
from goalos.life_goals.catalog import (
    default_life_config,
    get_profile,
    list_profiles,
    require_kind,
    strip_inbox_keep,
)
from goalos.schemas.enums import ApprovalStatus, GoalKind, GoalStatus, TaskStatus, ToneStyle
from goalos.schemas.models import (
    ActivateLifeGoalRequest,
    ApprovalDecision,
    ApprovalOut,
    ArtifactOut,
    ChatMessageCreate,
    ChatMessageOut,
    EvidenceOut,
    EventOut,
    GoalCreate,
    GoalOut,
    GoalRefineOut,
    GoalRefineRequest,
    GoalUpdate,
    InboxBatchDelete,
    LifeResultOut,
    MemoryCreate,
    MemoryOut,
    MilestoneOut,
    ProjectCreate,
    RunOut,
    TaskCreate,
    TaskOut,
)
from goalos.services.temporal_client import (
    TemporalUnavailable,
    start_goal_workflow,
    terminate_goal_workflow,
)
from goalos.util.time import is_expired
from goalos.util.zh_content import zh_text
from goalos.workspace.service import WorkspaceService
from pydantic import BaseModel, Field


class AuthRegister(BaseModel):
    email: str
    password: str = Field(min_length=8, description="至少 8 位")
    name: str = "User"


class AuthLogin(BaseModel):
    email: str
    password: str


def _store_workflow(goal: GoalRow, wf: dict[str, Any] | None) -> None:
    cfg = dict(goal.life_config or {})
    temporal = dict(cfg.get("temporal") or {})
    if wf and wf.get("workflow_id"):
        temporal["workflow_id"] = wf["workflow_id"]
        temporal["run_id"] = wf.get("run_id")
        temporal["updated_at"] = datetime.now(timezone.utc).isoformat()
    cfg["temporal"] = temporal
    goal.life_config = cfg
    flag_modified(goal, "life_config")


async def _stop_goal_workflow(goal: GoalRow, *, reason: str) -> None:
    cfg = dict(goal.life_config or {})
    temporal = dict(cfg.get("temporal") or {})
    wid = temporal.get("workflow_id")
    if wid:
        await terminate_goal_workflow(str(wid), reason=reason)
    temporal["workflow_id"] = None
    temporal["stopped_at"] = datetime.now(timezone.utc).isoformat()
    temporal["stop_reason"] = reason
    cfg["temporal"] = temporal
    goal.life_config = cfg
    flag_modified(goal, "life_config")


async def _queue_occasion_plan(
    goal: GoalRow,
    user_id: str,
    background_tasks: BackgroundTasks,
    *,
    force: bool,
) -> dict[str, Any] | None:
    """旅游/饭店：启动时生成一份方案；重新生成覆盖。不写入收件箱。"""
    from goalos.services.cadence import clear_stale_produce_job, is_produce_job_running
    from goalos.services.occasion import OCCASION_KINDS

    if (goal.kind or "") not in OCCASION_KINDS:
        return None
    cfg = dict(goal.life_config or {})
    cfg, cleared = clear_stale_produce_job(cfg)
    plan = cfg.get("plan") if isinstance(cfg.get("plan"), dict) else {}
    if not force and str(plan.get("body") or "").strip():
        if cleared:
            goal.life_config = cfg
            flag_modified(goal, "life_config")
        return None
    if is_produce_job_running(cfg):
        if cleared:
            goal.life_config = cfg
            flag_modified(goal, "life_config")
        return {"queued": False, "reason": "already_running"}
    cfg["produce_job"] = {
        "status": "running",
        "source": "plan",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "trigger": "regenerate" if force else "start",
    }
    goal.life_config = cfg
    flag_modified(goal, "life_config")
    background_tasks.add_task(_produce_goal_result_job, goal.id, user_id, "plan")
    return {"queued": True, "source": "plan"}


async def _maybe_queue_due_produce(
    goal: GoalRow,
    user_id: str,
    background_tasks: BackgroundTasks,
) -> dict[str, Any] | None:
    """启动时按创建时间/上次出刊 + cadence 判定，到期则后台自动出刊（无需人工）。"""
    from goalos.services.cadence import (
        clear_stale_produce_job,
        is_period_due,
        is_produce_job_running,
        resolve_cadence,
    )

    if not is_period_due(goal):
        return None
    cfg = dict(goal.life_config or {})
    cfg, cleared = clear_stale_produce_job(cfg)
    if cleared:
        goal.life_config = cfg
        flag_modified(goal, "life_config")
    if is_produce_job_running(cfg):
        return {"queued": False, "reason": "already_running", "cadence": resolve_cadence(goal)}
    cfg["produce_job"] = {
        "status": "running",
        "source": "schedule",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "trigger": "start_auto",
    }
    goal.life_config = cfg
    flag_modified(goal, "life_config")
    background_tasks.add_task(_produce_goal_result_job, goal.id, user_id, "schedule")
    return {"queued": True, "source": "schedule", "cadence": resolve_cadence(goal)}


@asynccontextmanager
async def lifespan(_: FastAPI):
    from goalos.boot.stack_check import StackCheckError, check_stack
    from goalos.governance.mcp_gateway import mcp_gateway
    from goalos.governance.registry import default_registry
    from goalos.observability.otel_setup import init_otel

    # 验收：基础设施强校验，禁止静默降级启动
    try:
        await check_stack()
    except StackCheckError as exc:
        raise RuntimeError(f"GoalOS 验收栈未就绪: {exc}") from exc

    init_otel()
    await init_db()
    # 触发 Langfuse/OTel 初始化（缺 Key 且 require_stack 会失败）
    get_traces()

    # 重启后 BackgroundTasks 已丢失，清掉卡在 running 的出刊状态
    try:
        from goalos.db.base import SessionLocal
        from goalos.services.cadence import mark_produce_job_interrupted

        async with SessionLocal() as session:
            goals = (await session.execute(select(GoalRow))).scalars().all()
            n_clear = 0
            for g in goals:
                cfg, hit = mark_produce_job_interrupted(dict(g.life_config or {}))
                if hit:
                    g.life_config = cfg
                    flag_modified(g, "life_config")
                    n_clear += 1
            if n_clear:
                await session.commit()
    except Exception:  # noqa: BLE001
        pass

    await mcp_gateway.discover_and_register(default_registry())
    yield
    get_traces().flush()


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
    kind_raw = getattr(row, "kind", None) or (row.life_config or {}).get("kind") or GoalKind.NEWS_BRIEF.value
    try:
        kind = GoalKind(kind_raw)
        profile = get_profile(kind)
        tone = profile.tone
        ns = profile.memory_namespace
    except ValueError:
        kind = GoalKind.NEWS_BRIEF
        tone = ToneStyle.RIGOROUS
        ns = "life.news_brief"
    return GoalOut(
        id=row.id,
        kind=kind,
        title=row.title,
        description=row.description,
        status=GoalStatus(row.status),
        deadline=row.deadline,
        weekly_hours=row.weekly_hours,
        current_level=row.current_level or {},
        life_config=getattr(row, "life_config", None) or {},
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
        clarifying_questions=list(row.clarifying_questions or []),
        token_budget=row.token_budget,
        tokens_used=row.tokens_used,
        tone=tone,
        memory_namespace=ns,
    )


def _user_public(user: UserRow) -> dict[str, Any]:
    prefs = user.preferences if isinstance(user.preferences, dict) else {}
    mode = str(prefs.get("approval_mode") or "ask")
    if mode not in {"ask", "auto", "full"}:
        mode = "ask"
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "username": str(prefs.get("username") or ""),
        "daily_summary": bool(prefs.get("daily_summary")),
        "notify_email": str(prefs.get("notify_email") or ""),
        "mail_enabled": mail_enabled_for(prefs),
        "mail_configured": smtp_configured(),
        "approval_mode": mode,
    }


def _auth_payload(user: UserRow, token: str) -> dict[str, Any]:
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": settings.jwt_expire_minutes * 60,
        "user": _user_public(user),
    }


async def _owned_goal(goal_id: str, session: AsyncSession, user: UserRow) -> GoalRow:
    row = await session.get(GoalRow, goal_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, "目标不存在")
    return row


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
        "require_stack": settings.require_stack,
        "postgres": settings.is_postgres,
        "redis": redis_ok,
        "sandbox": settings.sandbox_backend,
        "langfuse": bool(settings.langfuse_enabled and settings.langfuse_public_key),
        "temporal": settings.temporal_enabled,
        "mcp": settings.mcp_enabled,
        "otel": settings.otel_enabled,
        "allow_heuristic": settings.allow_heuristic,
        "auth_required": settings.auth_required,
        "deepseek_configured": settings.deepseek_configured,
        "deepseek_model": settings.resolved_deepseek_model if settings.deepseek_configured else None,
        "llm_provider": "deepseek" if settings.deepseek_configured else ("heuristic" if settings.allow_heuristic else "none"),
    }


@app.post("/api/auth/register")
async def auth_register(body: AuthRegister, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    email = body.email.strip().lower()
    if not email or "@" not in email:
        raise HTTPException(400, "请输入有效邮箱")
    existing = (await session.execute(select(UserRow).where(UserRow.email == email))).scalar_one_or_none()
    if existing:
        raise HTTPException(400, "该邮箱已注册")
    user = UserRow(email=email, name=(body.name or "用户").strip() or "用户", password_hash=hash_password(body.password))
    session.add(user)
    await session.commit()
    await session.refresh(user)
    token = create_access_token(user.id, {"email": user.email, "name": user.name})
    return _auth_payload(user, token)


@app.post("/api/auth/login")
async def auth_login(body: AuthLogin, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    email = body.email.strip().lower()
    user = (await session.execute(select(UserRow).where(UserRow.email == email))).scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "无该用户或密码错误")
    token = create_access_token(user.id, {"email": user.email, "name": user.name})
    return _auth_payload(user, token)


@app.get("/api/auth/me")
async def auth_me(user: UserRow = Depends(require_user)) -> dict[str, Any]:
    return _user_public(user)


_USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{2,20}$")


class PreferencesIn(BaseModel):
    daily_summary: bool | None = None
    notify_email: str | None = None
    mail_enabled: bool | None = None
    approval_mode: str | None = None
    username: str | None = None
    email: str | None = None


@app.patch("/api/auth/me")
async def update_me(
    body: PreferencesIn,
    user: UserRow = Depends(require_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    prefs = dict(user.preferences or {})
    if body.daily_summary is not None:
        prefs["daily_summary"] = bool(body.daily_summary)
    if body.notify_email is not None:
        email = body.notify_email.strip()
        if email and "@" not in email:
            raise HTTPException(400, "通知邮箱格式不正确")
        prefs["notify_email"] = email
    if body.mail_enabled is not None:
        prefs["mail_enabled"] = bool(body.mail_enabled)
    if body.approval_mode is not None:
        mode = body.approval_mode.strip().lower()
        if mode not in {"ask", "auto", "full"}:
            raise HTTPException(400, "权限档位只能是每次询问、自动审批或完全访问")
        prefs["approval_mode"] = mode
    if body.username is not None:
        username = body.username.strip().lstrip("@")
        if not _USERNAME_RE.fullmatch(username):
            raise HTTPException(400, "请使用 2-20 个字母、数字、句点、下划线或连字符")
        wanted = username.casefold()
        others = (await session.execute(select(UserRow).where(UserRow.id != user.id))).scalars()
        for other in others:
            other_prefs = other.preferences if isinstance(other.preferences, dict) else {}
            if str(other_prefs.get("username") or "").casefold() == wanted:
                raise HTTPException(400, "该用户名已被使用")
        prefs["username"] = username
    if body.email is not None:
        email = body.email.strip().lower()
        if "@" not in email or email.startswith("@") or email.endswith("@") or " " in email:
            raise HTTPException(400, "请输入有效的电子邮箱地址")
        if email != user.email:
            taken = (await session.execute(select(UserRow).where(UserRow.email == email))).scalar_one_or_none()
            if taken:
                raise HTTPException(400, "该电子邮箱已被使用")
            user.email = email
    user.preferences = prefs
    flag_modified(user, "preferences")
    await session.commit()
    return await auth_me(user)


class StudyReviewIn(BaseModel):
    passed: bool
    note: str = ""
    week: int | None = None


class StudyDayIn(BaseModel):
    day: str | None = None


@app.post("/api/goals/{goal_id}/study-review")
async def study_review(
    goal_id: str,
    body: StudyReviewIn,
    user: UserRow = Depends(require_user),
    session: AsyncSession = Depends(get_session),
) -> GoalOut:
    from datetime import date

    from goalos.life_goals.learn_pipeline import SH_TZ, apply_review, ensure_plan, plan_finished

    row = await session.get(GoalRow, goal_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, "任务不存在")
    if row.kind != "learn_tech":
        raise HTTPException(400, "这个任务不需要每周验收")
    cfg = dict(row.life_config or {})
    try:
        study = apply_review(
            ensure_plan(row),
            passed=body.passed,
            note=body.note,
            today=datetime.now(SH_TZ).date(),
            week_index=body.week,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    cfg["study"] = study
    row.life_config = cfg
    flag_modified(row, "life_config")
    row.status = GoalStatus.COMPLETED.value if plan_finished(study) else GoalStatus.ACTIVE.value
    row.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(row)
    return _goal_out(row)


@app.post("/api/goals/{goal_id}/study-day", response_model=GoalOut)
async def study_day(
    goal_id: str,
    body: StudyDayIn | None = None,
    user: UserRow = Depends(require_user),
    session: AsyncSession = Depends(get_session),
) -> GoalOut:
    from datetime import date

    from goalos.life_goals.learn_pipeline import SH_TZ, ensure_plan, submit_day

    row = await session.get(GoalRow, goal_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, "任务不存在")
    if row.kind != "learn_tech":
        raise HTTPException(400, "这个任务没有每日完成")
    today = datetime.now(SH_TZ).date()
    if body and body.day:
        try:
            today = date.fromisoformat(body.day[:10])
        except ValueError as exc:
            raise HTTPException(400, "日期格式应为 YYYY-MM-DD") from exc
    cfg = dict(row.life_config or {})
    stored = cfg.get("study") if isinstance(cfg.get("study"), dict) else None
    if not stored or not stored.get("weeks"):
        raise HTTPException(400, "请先生成方案，任务清单才会列出每周要求。")
    try:
        study = submit_day(ensure_plan(row), today)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    cfg["study"] = study
    row.life_config = cfg
    flag_modified(row, "life_config")
    if row.status == GoalStatus.WAITING_USER.value:
        row.status = GoalStatus.ACTIVE.value
    row.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(row)
    return _goal_out(row)


@app.get("/api/geo/reverse")
async def geo_reverse(
    lat: float,
    lng: float,
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    """浏览器定位后的逆地理。优先高德，无 Key 时退回可读地址或经纬度。"""
    from goalos.services.geo import GeoError, reverse_geocode

    _ = user
    try:
        return await reverse_geocode(lat, lng)
    except GeoError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/auth/logout")
async def auth_logout(user: UserRow = Depends(require_user)) -> dict[str, Any]:
    """无状态 JWT：服务端确认会话后由客户端清除令牌。"""
    return {"ok": True, "message": "已退出登录", "user_id": user.id}


@app.get("/api/life-goals/kinds")
async def life_goal_kinds() -> list[dict[str, Any]]:
    """当前默认支持的五类任务；其他类型不在此列表即不支持。"""
    return list_profiles()


@app.post("/api/life-goals/activate", response_model=GoalOut)
async def activate_life_goal(
    body: ActivateLifeGoalRequest,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> GoalOut:
    """从推荐任务一键激活：创建并进入进行中（DRAFT/WAITING_USER）。"""
    kind = require_kind(body.kind)
    profile = get_profile(kind)
    create_body = GoalCreate(
        kind=kind,
        title=body.title or profile.title_zh,
        description=body.description or profile.sample_description,
    )
    # 复用 create_goal 逻辑
    return await create_goal(create_body, background_tasks, session, user)


@app.post("/api/goals", response_model=GoalOut)
async def create_goal(
    body: GoalCreate,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> GoalOut:
    try:
        kind = require_kind(body.kind)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    from goalos.llm.deepseek import DeepSeekNotConfiguredError, require_deepseek_configured

    try:
        require_deepseek_configured()
    except DeepSeekNotConfiguredError as exc:
        raise HTTPException(503, str(exc)) from exc

    profile = get_profile(kind)
    life_config = strip_inbox_keep({**default_life_config(kind), **(body.life_config or {})})
    life_config["kind"] = kind.value
    life_config["llm_provider"] = "deepseek"

    adapter = get_adapter()
    try:
        parsed = await adapter.parse_goal(body.description)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"目标解析失败（须经 DeepSeek）：{exc}") from exc

    title = body.title or parsed.title or profile.title_zh
    deliverables = body.deliverables or parsed.deliverables or list(profile.deliverables)
    constraints = body.constraints or parsed.constraints
    criteria = body.acceptance_criteria or parsed.acceptance_criteria or list(profile.acceptance_criteria)

    # Life Goal：必填项已写在偏好或中文描述里则不再追问
    from goalos.life_goals.clarify import missing_clarifications

    prefs = life_config.get("preferences") if isinstance(life_config.get("preferences"), dict) else {}
    if kind.value == "learn_tech":
        from goalos.life_goals.learn_pipeline import long_goal_title, phrase_for_goal

        prefs = dict(prefs)
        text = str(prefs.get("goal_text") or prefs.get("tech_name") or "").strip()
        theme, phrase = phrase_for_goal(text)
        prefs["goal_text"] = text
        prefs["tech_name"] = text
        prefs["goal_theme"] = theme
        prefs["title_phrase"] = phrase
        life_config["preferences"] = prefs
        titled = long_goal_title(prefs, fallback=title)
        if titled:
            title = titled
    clarifying = missing_clarifications(
        profile.required_fields,
        description=body.description or "",
        prefs=prefs,
    )

    ws_service = WorkspaceService()
    ws = WorkspaceRow(root_path="")
    session.add(ws)
    await session.flush()

    goal = GoalRow(
        user_id=user.id,
        kind=kind.value,
        title=title,
        description=body.description,
        status=GoalStatus.WAITING_USER.value if clarifying else GoalStatus.DRAFT.value,
        deadline=body.deadline or parsed.deadline,
        weekly_hours=body.weekly_hours if body.weekly_hours is not None else parsed.weekly_hours,
        current_level=body.current_level or parsed.current_level,
        life_config=life_config,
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

    from goalos.services.cadence import ensure_schedule_anchor

    goal.life_config = ensure_schedule_anchor(goal)
    flag_modified(goal, "life_config")

    # 任务专属 Memory：语气 + 命名空间 + 默认偏好
    mem = MemoryService(session)
    await mem.write(
        goal.id,
        "semantic",
        (
            f"[{profile.memory_namespace}] 语气={profile.tone.value}；"
            f"{profile.tone_prompt} 默认周期={profile.default_cadence}。"
        ),
        source="life_goal_bootstrap",
        importance=0.95,
        namespace=profile.memory_namespace,
        metadata={"kind": kind.value, "tone": profile.tone.value, "keys": list(profile.memory_keys)},
    )

    root = ws_service.ensure(goal.id)
    ws.goal_id = goal.id
    ws.root_path = str(root)
    ws_service.write(
        goal.id,
        "inputs/goal.md",
        f"# {goal.title}\n\nkind: {kind.value}\n\n{goal.description}\n",
        source="user",
    )
    session.add(
        EventRow(
            goal_id=goal.id,
            kind="goal_created",
            message="Life Goal created",
            payload={"title": goal.title, "kind": kind.value},
        )
    )
    await session.commit()
    await session.refresh(goal)
    if kind.value == "learn_tech":
        await _queue_learn_checklist(session, goal, background_tasks)
    return _goal_out(goal)


def _new_chat_session(title: str) -> dict[str, str]:
    return {
        "id": f"ses_{uuid4().hex[:12]}",
        "title": title,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/api/projects", response_model=GoalOut)
async def create_project(
    body: ProjectCreate,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> GoalOut:
    """项目是一个文件夹，对应一个任务。里面的会话之后都服务这个任务。"""
    title = body.title.strip()
    if not title:
        raise HTTPException(400, "请填写项目名称")
    ws = WorkspaceRow(root_path="")
    session.add(ws)
    await session.flush()
    first = _new_chat_session("新会话")
    goal = GoalRow(
        user_id=user.id,
        kind=GoalKind.NEWS_BRIEF.value,
        title=title,
        description=title,
        status=GoalStatus.DRAFT.value,
        life_config={
            "is_project": True,
            "sessions": [first],
            "llm_provider": "deepseek",
        },
        workspace_id=ws.id,
        token_budget=settings.default_token_budget,
    )
    session.add(goal)
    await session.flush()
    root = WorkspaceService().ensure(goal.id)
    ws.goal_id = goal.id
    ws.root_path = str(root)
    session.add(
        EventRow(
            goal_id=goal.id,
            kind="project_created",
            message="Project folder created",
            payload={"title": title, "session_id": first["id"]},
        )
    )
    await session.commit()
    await session.refresh(goal)
    return _goal_out(goal)


@app.post("/api/goals/{goal_id}/sessions", response_model=GoalOut)
async def add_project_session(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> GoalOut:
    row = await _owned_goal(goal_id, session, user)
    cfg = dict(row.life_config or {})
    if not cfg.get("is_project"):
        raise HTTPException(400, "只有项目可以添加会话")
    sessions = [item for item in (cfg.get("sessions") or []) if isinstance(item, dict)]
    title = "新会话" if not sessions else f"新会话 {len(sessions) + 1}"
    sessions.append(_new_chat_session(title))
    cfg["sessions"] = sessions
    row.life_config = cfg
    flag_modified(row, "life_config")
    await session.commit()
    await session.refresh(row)
    return _goal_out(row)


@app.get("/api/goals", response_model=list[GoalOut])
async def list_goals(
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> list[GoalOut]:
    rows = (
        await session.execute(
            select(GoalRow).where(GoalRow.user_id == user.id).order_by(GoalRow.created_at.desc())
        )
    ).scalars().all()
    return [_goal_out(r) for r in rows]


async def _delete_goal_cascade(session: AsyncSession, goal_id: str) -> None:
    """删除任务时一并清理：子任务/运行/审批/记忆/产物/证据/事件/对话/出刊/工具调用/工作区/工作流。"""
    goal = await session.get(GoalRow, goal_id)
    workspace_id = goal.workspace_id if goal else None

    if goal:
        try:
            await _stop_goal_workflow(goal, reason="goal deleted")
        except Exception:  # noqa: BLE001 — 删除主路径不因工作流停止失败而中断
            pass

    # 任务记录与任务信息（按 goal_id）
    for model in (
        TaskRow,
        MilestoneRow,
        RunRow,
        ToolCallRow,
        ApprovalRow,
        MemoryRow,
        ArtifactRow,
        EvidenceRow,
        EventRow,
        ChatMessageRow,
        LifeResultRow,
    ):
        await session.execute(delete(model).where(model.goal_id == goal_id))  # type: ignore[arg-type]

    if goal:
        await session.delete(goal)

    # 工作区行 + 本地目录
    if workspace_id:
        ws = await session.get(WorkspaceRow, workspace_id)
        if ws:
            await session.delete(ws)
    else:
        orphan = (
            await session.execute(select(WorkspaceRow).where(WorkspaceRow.goal_id == goal_id))
        ).scalars().all()
        for ws in orphan:
            await session.delete(ws)

    try:
        WorkspaceService().remove(goal_id)
    except Exception:  # noqa: BLE001
        pass


def _result_out(
    row: LifeResultRow, *, goal_title: str | None = None, include_body: bool = True
) -> LifeResultOut:
    return LifeResultOut(
        id=row.id,
        user_id=row.user_id,
        goal_id=row.goal_id,
        kind=row.kind,
        title=row.title,
        summary=row.summary or "",
        body=(row.body or "") if include_body else "",
        read_at=row.read_at,
        created_at=row.created_at,
        is_read=row.read_at is not None,
        goal_title=goal_title,
    )


async def _goal_titles_map(session: AsyncSession, goal_ids: list[str]) -> dict[str, str]:
    ids = list({g for g in goal_ids if g})
    if not ids:
        return {}
    rows = (
        await session.execute(select(GoalRow.id, GoalRow.title).where(GoalRow.id.in_(ids)))
    ).all()
    return {str(r[0]): str(r[1] or "") for r in rows}


@app.post("/api/goals/purge-non-life")
async def purge_non_life_goals(
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    """删除当前用户下非五类 Life Goal 的历史任务（含旧 Agent Harness 目标）。"""
    allowed = {k.value for k in GoalKind}
    rows = (await session.execute(select(GoalRow).where(GoalRow.user_id == user.id))).scalars().all()
    deleted = 0
    for row in rows:
        kind = getattr(row, "kind", None) or (row.life_config or {}).get("kind")
        if kind not in allowed:
            await _delete_goal_cascade(session, row.id)
            deleted += 1
    await session.commit()
    return {"deleted": deleted, "supported_kinds": sorted(allowed)}


@app.post("/api/goals/purge-active")
async def purge_active_goals(
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    """删除当前用户所有进行中的任务（非 COMPLETED）。"""
    done = {
        GoalStatus.COMPLETED.value,
        GoalStatus.CANCELLED.value,
        GoalStatus.FAILED.value,
        GoalStatus.EXPIRED.value,
    }
    rows = (await session.execute(select(GoalRow).where(GoalRow.user_id == user.id))).scalars().all()
    deleted = 0
    for row in rows:
        if row.status not in done:
            await _delete_goal_cascade(session, row.id)
            deleted += 1
    await session.commit()
    return {"deleted": deleted}


@app.delete("/api/goals/{goal_id}")
async def delete_goal(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    """删除任务，并级联清理子任务、出刊、对话、审批、工作区等全部相关记录。"""
    await _owned_goal(goal_id, session, user)
    await _delete_goal_cascade(session, goal_id)
    await session.commit()
    return {"ok": True, "id": goal_id, "cascaded": True}


@app.get("/api/goals/{goal_id}", response_model=GoalOut)
async def get_goal(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> GoalOut:
    from goalos.life_goals.clarify import clear_satisfied_questions
    from goalos.services.cadence import clear_stale_produce_job

    row = await _owned_goal(goal_id, session, user)
    cfg, cleared = clear_stale_produce_job(dict(row.life_config or {}))
    if cleared:
        row.life_config = cfg
        flag_modified(row, "life_config")
    answered = clear_satisfied_questions(row)
    if answered:
        flag_modified(row, "clarifying_questions")
    rolled = False
    if (row.kind or "") == "learn_tech":
        from goalos.life_goals.learn_pipeline import SH_TZ, roll_open_week

        cfg = dict(row.life_config or {})
        study = cfg.get("study") if isinstance(cfg.get("study"), dict) else None
        if study and study.get("weeks"):
            import json

            before = json.dumps(study, ensure_ascii=False, sort_keys=True, default=str)
            rolled_study = roll_open_week(study, datetime.now(SH_TZ).date())
            after = json.dumps(rolled_study, ensure_ascii=False, sort_keys=True, default=str)
            if before != after:
                cfg["study"] = rolled_study
                row.life_config = cfg
                flag_modified(row, "life_config")
                rolled = True
    if cleared or answered or rolled:
        await session.commit()
        await session.refresh(row)
    return _goal_out(row)


@app.post("/api/goals/{goal_id}/plan/read", response_model=GoalOut)
async def mark_plan_read(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> GoalOut:
    row = await _owned_goal(goal_id, session, user)
    cfg = dict(row.life_config or {})
    plan = dict(cfg.get("plan") or {}) if isinstance(cfg.get("plan"), dict) else {}
    plan["unread"] = False
    cfg["plan"] = plan
    row.life_config = cfg
    flag_modified(row, "life_config")
    await session.commit()
    await session.refresh(row)
    return _goal_out(row)


@app.get("/api/goals/{goal_id}/chat", response_model=list[ChatMessageOut])
async def list_goal_chat(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> list[ChatMessageOut]:
    await _owned_goal(goal_id, session, user)
    from goalos.services.goal_chat import list_messages

    rows = await list_messages(session, goal_id)
    return [
        ChatMessageOut(
            id=r.id,
            goal_id=r.goal_id,
            role=r.role,
            content=r.content,
            created_at=r.created_at,
            metadata=r.metadata_json or {},
        )
        for r in rows
    ]


@app.post("/api/goals/{goal_id}/chat", response_model=ChatMessageOut)
async def post_goal_chat(
    goal_id: str,
    body: ChatMessageCreate,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> ChatMessageOut:
    goal = await _owned_goal(goal_id, session, user)
    from goalos.llm.deepseek import DeepSeekNotConfiguredError
    from goalos.services.goal_chat import chat as goal_chat

    try:
        asst = await goal_chat(
            session, goal, body.content, body.session_id, confirm=body.confirm, confirm_question=body.confirm_question
        )
        await _queue_learn_checklist(session, goal, background_tasks)
    except DeepSeekNotConfiguredError as exc:
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"对话失败（DeepSeek）：{exc}") from exc
    return ChatMessageOut(
        id=asst.id,
        goal_id=asst.goal_id,
        role=asst.role,
        content=asst.content,
        created_at=asst.created_at,
        metadata=asst.metadata_json or {},
    )


def _message_out(asst: Any) -> dict[str, Any]:
    created = getattr(asst, "created_at", None)
    return {
        "id": asst.id,
        "goal_id": asst.goal_id,
        "role": asst.role,
        "content": asst.content,
        "created_at": created.isoformat() if hasattr(created, "isoformat") else created,
        "metadata": asst.metadata_json or {},
    }


@app.post("/api/goals/{goal_id}/chat/stream")
async def post_goal_chat_stream(
    goal_id: str,
    body: ChatMessageCreate,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> StreamingResponse:
    """边生成边把片段推给页面，不等整段写完再一次性返回。"""
    goal = await _owned_goal(goal_id, session, user)
    from goalos.llm.deepseek import DeepSeekNotConfiguredError
    from goalos.services.goal_chat import chat as goal_chat

    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    async def on_delta(text: str) -> None:
        if text == "\0":
            await queue.put({"type": "reset"})
            return
        await queue.put({"type": "delta", "text": text})

    async def run() -> None:
        try:
            asst = await goal_chat(
                session,
                goal,
                body.content,
                body.session_id,
                on_delta=on_delta,
                confirm=body.confirm,
                confirm_question=body.confirm_question,
            )
            await _queue_learn_checklist(session, goal, background_tasks)
            await queue.put({"type": "done", "message": _message_out(asst)})
        except DeepSeekNotConfiguredError as exc:
            await queue.put({"type": "error", "message": str(exc)})
        except Exception as exc:  # noqa: BLE001
            await queue.put({"type": "error", "message": f"对话失败（DeepSeek）：{exc}"})
        finally:
            await queue.put(None)

    task = asyncio.create_task(run())

    async def gen():
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        finally:
            if not task.done():
                await task

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@app.delete("/api/goals/{goal_id}/chat")
async def clear_goal_chat(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    """清空该任务的历史对话。"""
    await _owned_goal(goal_id, session, user)
    from goalos.services.goal_chat import clear_messages

    deleted = await clear_messages(session, goal_id)
    return {"ok": True, "deleted": deleted}


@app.post("/api/goals/{goal_id}/refine", response_model=GoalRefineOut)
async def refine_goal(
    goal_id: str,
    body: GoalRefineRequest,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> GoalRefineOut:
    goal = await _owned_goal(goal_id, session, user)
    from goalos.llm.deepseek import DeepSeekNotConfiguredError
    from goalos.services.goal_chat import refine as goal_refine

    try:
        result = await goal_refine(
            session,
            goal,
            body.instruction,
            create_subtask=bool(getattr(body, "create_subtask", True)),
            update_description=bool(
                getattr(body, "update_description", None)
                if getattr(body, "update_description", None) is not None
                else getattr(body, "apply_to_description", False)
            ),
        )
    except DeepSeekNotConfiguredError as exc:
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"细化调整失败（DeepSeek）：{exc}") from exc

    sub = result.get("subtask")
    sub_out = None
    if sub is not None:
        sub_out = TaskOut(
            id=sub.id,
            goal_id=sub.goal_id,
            milestone_id=sub.milestone_id,
            title=sub.title,
            description=sub.description,
            status=TaskStatus(sub.status),
            priority=sub.priority,
            required_agent=sub.required_agent,
            required_tools=sub.required_tools or [],
            acceptance_criteria=sub.acceptance_criteria or [],
            risk_level=sub.risk_level,  # type: ignore[arg-type]
            depends_on=sub.depends_on or [],
            result_summary=sub.result_summary,
            retry_count=sub.retry_count,
        )
    return GoalRefineOut(
        goal=_goal_out(result["goal"]),
        reply=result["summary"],
        subtask=sub_out,
        applied=result.get("applied") or {},
    )


@app.patch("/api/goals/{goal_id}", response_model=GoalOut)
async def update_goal(
    goal_id: str,
    body: GoalUpdate,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> GoalOut:
    """编辑任务信息；禁止通过本接口修改 status / created_at。"""
    row = await _owned_goal(goal_id, session, user)
    data = body.model_dump(exclude_unset=True)
    # 创建时间、任务状态不可在编辑页手动改写
    data.pop("status", None)
    data.pop("created_at", None)
    stored_prefs = (row.life_config or {}).get("preferences") if isinstance(row.life_config, dict) else {}
    old_learn_prefs = dict(stored_prefs) if isinstance(stored_prefs, dict) else {}
    if "life_config" in data and data["life_config"] is not None:
        from goalos.services.cadence import normalize_schedule_anchor_input

        incoming = dict(data.pop("life_config") or {})
        if "schedule_anchor" in incoming:
            norm = normalize_schedule_anchor_input(
                str(incoming["schedule_anchor"]) if incoming["schedule_anchor"] is not None else None
            )
            if norm:
                incoming["schedule_anchor"] = norm
                incoming["schedule_anchor_reason"] = "edit"
                incoming["schedule_anchor_updated_at"] = datetime.now(timezone.utc).isoformat()
            else:
                incoming.pop("schedule_anchor", None)
        merged = strip_inbox_keep({**(row.life_config or {}), **incoming})
        row.life_config = merged
        flag_modified(row, "life_config")
    for k, v in data.items():
        setattr(row, k, v)
    if (row.kind or "") == "learn_tech":
        from goalos.life_goals.learn_pipeline import (
            SH_TZ,
            build_study_plan,
            long_goal_title,
            prepare_long_goal_prefs,
            propose_week_specs,
        )
        from goalos.llm.deepseek import get_deepseek_client

        cfg = dict(row.life_config or {})
        prefs = dict(cfg.get("preferences") or {}) if isinstance(cfg.get("preferences"), dict) else {}
        text_changed = str(prefs.get("goal_text") or "") != str(old_learn_prefs.get("goal_text") or old_learn_prefs.get("tech_name") or "")
        weeks_changed = str(prefs.get("week_count") or "") != str(old_learn_prefs.get("week_count") or "")
        if text_changed or not prefs.get("title_phrase"):
            prefs = await prepare_long_goal_prefs(prefs, get_deepseek_client())
            cfg["preferences"] = prefs
            row.life_config = cfg
            flag_modified(row, "life_config")
        titled = long_goal_title(prefs, fallback=row.title)
        if titled:
            row.title = titled
        study = cfg.get("study") if isinstance(cfg.get("study"), dict) else None
        weeks = study.get("weeks") if isinstance(study, dict) else None
        touched = text_changed or weeks_changed
        progressed = isinstance(weeks, list) and any(
            isinstance(week, dict) and (week.get("status") == "passed" or week.get("outcome") in {"early", "done", "late"})
            for week in weeks
        )
        if touched and not progressed:
            try:
                specs = await propose_week_specs(row, get_deepseek_client())
                fresh = build_study_plan(row, today=datetime.now(SH_TZ).date(), specs=specs)
                cfg["study"] = fresh
                row.life_config = cfg
                flag_modified(row, "life_config")
                if fresh.get("title"):
                    row.title = str(fresh["title"])
            except Exception as exc:  # noqa: BLE001
                import logging

                logging.getLogger("goalos.learn").warning("learn plan on edit skipped err=%s", exc)
        elif isinstance(study, dict):
            study["title"] = row.title
            study["tech"] = prefs.get("goal_text") or study.get("tech")
            study["theme"] = prefs.get("goal_theme") or study.get("theme")
            cfg["study"] = study
            row.life_config = cfg
            flag_modified(row, "life_config")
    row.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(row)
    return _goal_out(row)


_LIFE_KINDS = {"news_brief", "media_reco", "novel_reco", "trip_plan", "dining_reco", "learn_tech"}


async def _drop_builtin_life_approvals(session: AsyncSession, *, user_id: str | None = None, goal: GoalRow | None = None) -> None:
    """五类任务的启动/生成不再要审批。会话发起的待批（approval_source=chat）保留。"""
    stmt = (
        select(ApprovalRow, GoalRow)
        .join(GoalRow, GoalRow.id == ApprovalRow.goal_id)
        .where(ApprovalRow.status == ApprovalStatus.PENDING.value)
    )
    if goal is not None:
        stmt = stmt.where(ApprovalRow.goal_id == goal.id)
    elif user_id:
        stmt = stmt.where(GoalRow.user_id == user_id)
    else:
        return
    rows = (await session.execute(stmt)).all()
    changed = False
    goals: dict[str, GoalRow] = {}
    chat_left: set[str] = set()
    for appr, grow in rows:
        kind = (grow.kind or (grow.life_config or {}).get("kind") or "").strip()
        if kind not in _LIFE_KINDS:
            continue
        goals[grow.id] = grow
        source = str((appr.arguments or {}).get("approval_source") or "builtin")
        if source == "chat":
            chat_left.add(grow.id)
            continue
        appr.status = ApprovalStatus.CANCELLED.value
        appr.comment = "内置启动与生成不再需要审批"
        changed = True
        if appr.task_id:
            task = await session.get(TaskRow, appr.task_id)
            if task and task.status == TaskStatus.WAITING_APPROVAL.value:
                task.status = TaskStatus.READY.value
    if goal is not None:
        kind = (goal.kind or (goal.life_config or {}).get("kind") or "").strip()
        if kind in _LIFE_KINDS:
            goals[goal.id] = goal
    for gid, grow in goals.items():
        if gid in chat_left:
            continue
        if grow.status == GoalStatus.WAITING_APPROVAL.value:
            grow.status = GoalStatus.PAUSED.value
            changed = True
    if changed:
        await session.commit()


@app.post("/api/goals/{goal_id}/start")
async def start_goal(
    goal_id: str,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    """启动推进：状态持久化为 ACTIVE；按 cadence 到期则自动出刊；经 Temporal 执行。"""
    row = await _owned_goal(goal_id, session, user)
    await _drop_builtin_life_approvals(session, goal=row)
    await session.refresh(row)
    if row.status == GoalStatus.WAITING_APPROVAL.value:
        raise HTTPException(409, "当前有待审批，请先到收件箱处理后再启动")
    if row.clarifying_questions:
        row.status = GoalStatus.WAITING_USER.value
        await session.commit()
        raise HTTPException(
            409,
            detail={
                "code": "WAITING_USER",
                "message": "还有必要信息没确认，任务已暂停，请先选择后再启动",
                "questions": row.clarifying_questions,
            },
        )
    if row.status == GoalStatus.ACTIVE.value:
        temporal = (row.life_config or {}).get("temporal") or {}
        if temporal.get("workflow_id"):
            return {
                "status": "ALREADY_ACTIVE",
                "goal_status": row.status,
                "message": "任务已在推进中。",
                "workflow_id": temporal.get("workflow_id"),
            }

    row.status = GoalStatus.ACTIVE.value
    auto = await _maybe_queue_due_produce(row, user.id, background_tasks)
    plan_auto = await _queue_occasion_plan(row, user.id, background_tasks, force=False)
    await session.commit()

    out: dict[str, Any] = {"goal_status": GoalStatus.ACTIVE.value, "auto_produce": auto, "plan": plan_auto}
    if settings.temporal_enabled:
        try:
            wf = await start_goal_workflow(goal_id)
            row = await _owned_goal(goal_id, session, user)
            _store_workflow(row, wf)
            await session.commit()
            out.update({"status": "TEMPORAL_STARTED", **wf})
            if plan_auto and plan_auto.get("queued"):
                out["message"] = "已进入执行中，正在生成方案。完成后可从清单按钮查看。"
            elif auto and auto.get("queued"):
                out["message"] = "已进入执行中；按创建时间与周期判定本期已到期，正在自动生成并投递收件箱。"
            else:
                out["message"] = "已进入执行中。出刊将按创建时间与设定周期自动判定，启动本身不会立刻生成。"
            return out
        except TemporalUnavailable as exc:
            row = await _owned_goal(goal_id, session, user)
            row.status = GoalStatus.PAUSED.value
            await session.commit()
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    if settings.require_stack:
        raise HTTPException(503, "验收模式禁止非 Temporal 执行")

    runtime = AgentRuntime(session)
    result = await runtime.run_goal(goal_id)
    out.update({"status": "SYNC_STARTED", **(result if isinstance(result, dict) else {})})
    return out


@app.post("/api/goals/{goal_id}/pause", response_model=GoalOut)
async def pause_goal(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> GoalOut:
    from goalos.services.cadence import reset_schedule_anchor_on_pause

    row = await _owned_goal(goal_id, session, user)
    await _stop_goal_workflow(row, reason="user pause")
    row.status = GoalStatus.PAUSED.value
    # 暂停：周期时间戳改为当前，后续自动出刊从新锚点重算
    cfg = reset_schedule_anchor_on_pause(row)
    row.life_config = cfg
    flag_modified(row, "life_config")
    await session.commit()
    await session.refresh(row)
    return _goal_out(row)


@app.post("/api/goals/{goal_id}/resume")
async def resume_goal(
    goal_id: str,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    """恢复推进：同启动，含周期到期自动出刊。"""
    row = await _owned_goal(goal_id, session, user)
    await _drop_builtin_life_approvals(session, goal=row)
    await session.refresh(row)
    if row.status == GoalStatus.WAITING_APPROVAL.value:
        raise HTTPException(409, "当前有待审批，请先到收件箱处理后再启动")
    if row.clarifying_questions:
        row.status = GoalStatus.WAITING_USER.value
        await session.commit()
        raise HTTPException(
            409,
            detail={
                "code": "WAITING_USER",
                "message": "还有必要信息没确认，任务已暂停，请先选择后再恢复",
                "questions": row.clarifying_questions,
            },
        )
    row.status = GoalStatus.ACTIVE.value
    auto = await _maybe_queue_due_produce(row, user.id, background_tasks)
    plan_auto = await _queue_occasion_plan(row, user.id, background_tasks, force=False)
    await session.commit()

    out: dict[str, Any] = {"goal_status": GoalStatus.ACTIVE.value, "auto_produce": auto, "plan": plan_auto}
    if settings.temporal_enabled:
        try:
            wf = await start_goal_workflow(goal_id)
            row = await _owned_goal(goal_id, session, user)
            _store_workflow(row, wf)
            await session.commit()
            out.update({"status": "TEMPORAL_STARTED", **wf})
            if plan_auto and plan_auto.get("queued"):
                out["message"] = "已恢复执行中，正在生成方案。"
            else:
                out["message"] = (
                    "已恢复执行中；按创建时间与周期判定本期已到期，正在自动生成。"
                    if auto and auto.get("queued")
                    else "已恢复执行中。出刊按创建时间与周期自动判定，不会因启动立刻生成。"
                )
            return out
        except TemporalUnavailable as exc:
            row = await _owned_goal(goal_id, session, user)
            row.status = GoalStatus.PAUSED.value
            await session.commit()
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    if settings.require_stack:
        raise HTTPException(503, "验收模式禁止非 Temporal 执行")

    runtime = AgentRuntime(session)
    result = await runtime.run_goal(goal_id)
    out.update({"status": "SYNC_STARTED", **(result if isinstance(result, dict) else {})})
    return out


@app.post("/api/goals/{goal_id}/cancel", response_model=GoalOut)
async def cancel_goal(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> GoalOut:
    row = await _owned_goal(goal_id, session, user)
    await _stop_goal_workflow(row, reason="user cancel")
    row.status = GoalStatus.CANCELLED.value
    await session.commit()
    await session.refresh(row)
    return _goal_out(row)


@app.post("/api/goals/{goal_id}/answer")
async def answer_clarifications(
    goal_id: str,
    body: dict[str, Any],
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> GoalOut:
    row = await _owned_goal(goal_id, session, user)
    answers = body.get("answers") or {}
    if not isinstance(answers, dict):
        raise HTTPException(400, "answers 须为对象（问题→回答）")
    if body.get("weekly_hours") is not None:
        try:
            row.weekly_hours = float(body["weekly_hours"])
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, "weekly_hours 须为数字") from exc
    if body.get("deadline"):
        row.deadline = str(body["deadline"])
    note = body.get("note")
    answer_text = "；".join(f"{k}: {v}" for k, v in answers.items()) if answers else ""
    extra = "\n".join(x for x in (note, answer_text) if x)
    from goalos.life_goals.clarify import apply_confirmed

    cfg = dict(row.life_config or {})
    prefs = dict(cfg.get("preferences") or {})
    desc = row.description or ""
    for key, value in answers.items():
        prefs, desc = apply_confirmed(prefs, desc, str(key), str(value))
    row.description = desc
    if prefs:
        cfg["preferences"] = prefs
        row.life_config = cfg
        flag_modified(row, "life_config")
    if extra:
        row.background = ((row.background or "") + f"\n\nUser answers:\n{extra}").strip()
        # 写入任务专属 Memory，便于长期对话使用
        mem = MemoryService(session)
        ns = (row.life_config or {}).get("memory_namespace")
        await mem.write(
            row.id,
            "semantic",
            f"用户澄清偏好：{extra[:1500]}",
            source="user_answer",
            importance=0.85,
            namespace=ns,
        )
    row.clarifying_questions = []
    row.status = GoalStatus.DRAFT.value
    await session.commit()
    await session.refresh(row)
    return _goal_out(row)


@app.get("/api/goals/{goal_id}/milestones", response_model=list[MilestoneOut])
async def list_milestones(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> list[MilestoneOut]:
    await _owned_goal(goal_id, session, user)
    rows = (
        await session.execute(select(MilestoneRow).where(MilestoneRow.goal_id == goal_id).order_by(MilestoneRow.order_index))
    ).scalars().all()
    dirty = False
    out: list[MilestoneOut] = []
    for r in rows:
        title = zh_text(r.title)
        desc = zh_text(r.description) if r.description else r.description
        if title != r.title or (desc or None) != (r.description or None):
            r.title = title
            r.description = desc
            dirty = True
        out.append(
            MilestoneOut(
                id=r.id,
                goal_id=r.goal_id,
                title=title,
                description=desc,
                order_index=r.order_index,
                status=TaskStatus(r.status) if r.status in TaskStatus._value2member_map_ else TaskStatus.PENDING,
                acceptance_criteria=r.acceptance_criteria or [],
            )
        )
    if dirty:
        await session.commit()
    return out


@app.get("/api/goals/{goal_id}/tasks", response_model=list[TaskOut])
async def list_tasks(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> list[TaskOut]:
    await _owned_goal(goal_id, session, user)
    rows = (await session.execute(select(TaskRow).where(TaskRow.goal_id == goal_id))).scalars().all()
    dirty = False
    out: list[TaskOut] = []
    for r in rows:
        title = zh_text(r.title)
        desc = zh_text(r.description) if r.description else r.description
        summary = zh_text(r.result_summary) if r.result_summary else r.result_summary
        if title != r.title or (desc or None) != (r.description or None) or (summary or None) != (r.result_summary or None):
            r.title = title
            r.description = desc
            r.result_summary = summary
            dirty = True
        out.append(
            TaskOut(
                id=r.id,
                goal_id=r.goal_id,
                milestone_id=r.milestone_id,
                title=title,
                description=desc,
                status=TaskStatus(r.status),
                priority=r.priority,
                required_agent=r.required_agent,
                required_tools=r.required_tools or [],
                acceptance_criteria=r.acceptance_criteria or [],
                risk_level=r.risk_level,  # type: ignore[arg-type]
                depends_on=r.depends_on or [],
                result_summary=summary,
                retry_count=r.retry_count,
            )
        )
    if dirty:
        await session.commit()
    return out


@app.post("/api/goals/{goal_id}/tasks", response_model=TaskOut)
async def create_task(
    goal_id: str,
    body: TaskCreate,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> TaskOut:
    await _owned_goal(goal_id, session, user)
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
async def list_runs(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> list[RunOut]:
    await _owned_goal(goal_id, session, user)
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


@app.get("/api/inbox/results", response_model=list[LifeResultOut])
async def list_inbox_results(
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> list[LifeResultOut]:
    rows = (
        await session.execute(
            select(LifeResultRow)
            .options(
                load_only(
                    LifeResultRow.id,
                    LifeResultRow.user_id,
                    LifeResultRow.goal_id,
                    LifeResultRow.kind,
                    LifeResultRow.title,
                    LifeResultRow.summary,
                    LifeResultRow.read_at,
                    LifeResultRow.created_at,
                )
            )
            .where(LifeResultRow.user_id == user.id)
            .order_by(LifeResultRow.created_at.desc())
        )
    ).scalars().all()
    titles = await _goal_titles_map(session, [r.goal_id for r in rows])
    return [
        _result_out(r, goal_title=titles.get(r.goal_id) or None, include_body=False) for r in rows
    ]


@app.get("/api/inbox/results/{result_id}", response_model=LifeResultOut)
async def get_inbox_result(
    result_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> LifeResultOut:
    row = await session.get(LifeResultRow, result_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, "结果不存在")
    titles = await _goal_titles_map(session, [row.goal_id])
    return _result_out(row, goal_title=titles.get(row.goal_id) or None)


@app.post("/api/inbox/results/{result_id}/read", response_model=LifeResultOut)
async def mark_inbox_result_read(
    result_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> LifeResultOut:
    row = await session.get(LifeResultRow, result_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, "结果不存在")
    if row.read_at is None:
        row.read_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(row)
    titles = await _goal_titles_map(session, [row.goal_id])
    return _result_out(row, goal_title=titles.get(row.goal_id) or None)


@app.delete("/api/inbox/results/{result_id}")
async def delete_inbox_result(
    result_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    row = await session.get(LifeResultRow, result_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, "结果不存在")
    await session.delete(row)
    await session.commit()
    return {"ok": True, "id": result_id}


@app.post("/api/inbox/results/batch-delete")
async def batch_delete_inbox_results(
    body: InboxBatchDelete,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    deleted = 0
    for rid in body.ids or []:
        row = await session.get(LifeResultRow, rid)
        if row and row.user_id == user.id:
            await session.delete(row)
            deleted += 1
    await session.commit()
    return {"deleted": deleted}


@app.get("/api/goals/{goal_id}/results", response_model=list[LifeResultOut])
async def list_goal_results(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> list[LifeResultOut]:
    await _owned_goal(goal_id, session, user)
    rows = (
        await session.execute(
            select(LifeResultRow)
            .where(LifeResultRow.goal_id == goal_id)
            .order_by(LifeResultRow.created_at.desc())
            .limit(5)
        )
    ).scalars().all()
    titles = await _goal_titles_map(session, [goal_id])
    gt = titles.get(goal_id) or None
    return [_result_out(r, goal_title=gt) for r in rows]


async def _produce_chat_inbox_job(goal_id: str, user_id: str, brief: str) -> None:
    """按审批里保存的对话要求写入收件箱，不读取任务设定。"""
    from goalos.db.base import SessionLocal
    from goalos.services.life_results import publish_chat_inbox

    async with SessionLocal() as session:
        goal = (await session.execute(select(GoalRow).where(GoalRow.id == goal_id))).scalar_one_or_none()
        if not goal:
            return
        try:
            row = await publish_chat_inbox(session, goal, user_id, brief)
            session.add(
                ChatMessageRow(
                    goal_id=goal.id,
                    role="assistant",
                    content=f"已写入收件箱：{row.title}",
                    metadata_json={"kind": "inbox_published", "result_id": row.id},
                )
            )
            await session.commit()
        except Exception as exc:  # noqa: BLE001
            session.add(
                ChatMessageRow(
                    goal_id=goal_id,
                    role="assistant",
                    content=f"没有写入收件箱：{str(exc)[:180]}",
                    metadata_json={"kind": "inbox_failed"},
                )
            )
            await session.commit()


async def _queue_learn_checklist(session: AsyncSession, goal: GoalRow, background_tasks: BackgroundTasks) -> None:
    """必填项还没确认时不生成清单；确认之后才排队。"""
    if (goal.kind or "") != "learn_tech":
        return
    cfg = dict(goal.life_config or {})
    if goal.clarifying_questions:
        job = cfg.get("study_job") if isinstance(cfg.get("study_job"), dict) else {}
        if job.get("status") != "held":
            cfg["study_job"] = {"status": "held", "reason": "waiting for required fields"}
            goal.life_config = cfg
            flag_modified(goal, "life_config")
            await session.commit()
        return
    study = cfg.get("study") if isinstance(cfg.get("study"), dict) else None
    if isinstance(study, dict) and study.get("weeks"):
        return
    job = cfg.get("study_job") if isinstance(cfg.get("study_job"), dict) else {}
    if job.get("status") == "running":
        return
    cfg["study_job"] = {"status": "running", "started_at": datetime.now(timezone.utc).isoformat()}
    goal.life_config = cfg
    flag_modified(goal, "life_config")
    await session.commit()
    background_tasks.add_task(_learn_checklist_job, goal.id)


async def _learn_checklist_job(goal_id: str) -> None:
    """创建后在后台生成任务名和每周清单，不占用创建请求。"""
    import logging

    from goalos.db.base import SessionLocal
    from goalos.life_goals.learn_pipeline import ensure_study, long_goal_title, prepare_long_goal_prefs
    from goalos.llm.deepseek import get_deepseek_client

    log = logging.getLogger("goalos.learn")
    async with SessionLocal() as session:
        goal = await session.get(GoalRow, goal_id)
        if not goal:
            return
        if goal.clarifying_questions:
            cfg = dict(goal.life_config or {})
            cfg["study_job"] = {"status": "held", "reason": "waiting for required fields"}
            goal.life_config = cfg
            flag_modified(goal, "life_config")
            await session.commit()
            return
        cfg = dict(goal.life_config or {})
        try:
            prefs = cfg.get("preferences") if isinstance(cfg.get("preferences"), dict) else {}
            prefs = await prepare_long_goal_prefs(dict(prefs), get_deepseek_client())
            cfg["preferences"] = prefs
            goal.life_config = cfg
            goal.title = long_goal_title(prefs, fallback=goal.title)
            study = None
            last_exc: Exception | None = None
            client = get_deepseek_client()
            for _ in range(2):
                try:
                    study = await ensure_study(goal, client)
                    last_exc = None
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    log.warning("learn checklist attempt failed goal=%s err=%s", goal_id, exc)
            if study is None:
                raise last_exc or RuntimeError("任务清单没有生成")
            cfg = dict(goal.life_config or {})
            cfg["preferences"] = prefs
            cfg["study"] = study
            if study.get("title"):
                goal.title = str(study["title"])
            cfg["study_job"] = {
                "status": "ready",
                "finished_at": datetime.now(timezone.utc).isoformat(),
            }
            goal.life_config = cfg
            flag_modified(goal, "life_config")
            goal.updated_at = datetime.now(timezone.utc)
            await session.commit()
            log.info("learn checklist ready goal=%s", goal_id)
        except Exception as exc:  # noqa: BLE001
            log.warning("learn checklist failed goal=%s err=%s", goal_id, exc)
            goal = await session.get(GoalRow, goal_id)
            if not goal:
                return
            cfg = dict(goal.life_config or {})
            cfg["study_job"] = {
                "status": "failed",
                "error": str(exc)[:180],
                "finished_at": datetime.now(timezone.utc).isoformat(),
            }
            goal.life_config = cfg
            flag_modified(goal, "life_config")
            await session.commit()


async def _produce_goal_result_job(goal_id: str, user_id: str, source: str = "manual") -> None:
    """后台生成：schedule 按积压周期窗补发多份；manual 单期；同日期范围不重复。"""
    from goalos.db.base import SessionLocal
    from goalos.services.life_results import produce_due_catchup, produce_period_result

    src = source if source in ("schedule", "plan") else "manual"
    async with SessionLocal() as session:
        goal = (await session.execute(select(GoalRow).where(GoalRow.id == goal_id))).scalar_one_or_none()
        if not goal:
            return
        try:
            skipped = False
            if src == "plan":
                from goalos.services.occasion import save_occasion_plan

                await save_occasion_plan(session, goal)
                produced = 1
            elif src == "schedule":
                rows = await produce_due_catchup(session, goal, user_id)
                produced = len(rows)
            else:
                row = await produce_period_result(session, goal, user_id, source="manual")
                produced = 1 if row is not None else 0
                skipped = row is None
            goal = (await session.execute(select(GoalRow).where(GoalRow.id == goal_id))).scalar_one_or_none()
            if goal:
                cfg = dict(goal.life_config or {})
                cfg["produce_job"] = {
                    "status": "done",
                    "source": src,
                    "finished_at": datetime.now(timezone.utc).isoformat(),
                    "produced": produced,
                    "skipped_duplicate": skipped,
                }
                goal.life_config = cfg
                flag_modified(goal, "life_config")
                await session.commit()
        except Exception as exc:  # noqa: BLE001
            goal = (await session.execute(select(GoalRow).where(GoalRow.id == goal_id))).scalar_one_or_none()
            if goal:
                cfg = dict(goal.life_config or {})
                cfg["produce_job"] = {
                    "status": "failed",
                    "source": src,
                    "finished_at": datetime.now(timezone.utc).isoformat(),
                    "error": str(exc)[:500],
                }
                goal.life_config = cfg
                flag_modified(goal, "life_config")
                await session.commit()


class ProduceRequest(BaseModel):
    source: str = "manual"  # manual | schedule


@app.post("/api/goals/{goal_id}/results/produce")
async def produce_goal_result(
    goal_id: str,
    background_tasks: BackgroundTasks,
    body: ProduceRequest | None = None,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    """生成方案：新闻等按周期写入收件箱；旅游和饭店覆盖任务上的一份清单，不进收件箱。"""
    from goalos.services.cadence import clear_stale_produce_job, is_produce_job_running

    goal = await _owned_goal(goal_id, session, user)
    src = (body.source if body else "manual") or "manual"
    if (goal.kind or "") in ("trip_plan", "dining_reco"):
        src = "plan"
    elif src not in ("manual", "schedule"):
        src = "manual"
    if src in ("manual", "plan") and goal.status not in (GoalStatus.ACTIVE.value, "RUNNING"):
        return {"ok": False, "status": "not_started", "message": "请先启动任务后再生成。"}
    cfg = dict(goal.life_config or {})
    cfg, cleared = clear_stale_produce_job(cfg)
    if cleared:
        goal.life_config = cfg
        flag_modified(goal, "life_config")
        await session.commit()
    if is_produce_job_running(cfg):
        return {
            "ok": True,
            "status": "running",
            "message": "正在生成，完成前不能再次生成。",
        }
    cfg["produce_job"] = {
        "status": "running",
        "source": src,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    goal.life_config = cfg
    flag_modified(goal, "life_config")
    await session.commit()
    background_tasks.add_task(_produce_goal_result_job, goal_id, user.id, src)
    return {
        "ok": True,
        "status": "queued",
        "message": "已安排生成。旅游和饭店完成后在清单中查看；其他任务进入收件箱。",
    }


@app.get("/api/inbox/unread-count")
async def inbox_unread_count(
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, int]:
    n = await session.scalar(
        select(func.count())
        .select_from(LifeResultRow)
        .where(
            LifeResultRow.user_id == user.id,
            LifeResultRow.read_at.is_(None),
        )
    )
    return {"count": int(n or 0)}


def _approval_risk_summary(tool_name: str, risk_level: str) -> str:
    tool = tool_name or ""
    if tool == "life.produce":
        return "需要确认：由对话发起的生成。任务页上的启动和生成不在此列。"
    if tool in ("sandbox.exec", "EXECUTE_SANDBOX") or tool.startswith("EXECUTE_"):
        return "高风险：允许在隔离沙箱内执行系统命令（可能安装依赖、读写文件、跑脚本）"
    if tool == "network.request":
        return "高风险：允许发起外网请求"
    level = (risk_level or "").lower()
    if level in ("high", "critical"):
        return f"高风险工具操作（{tool}）"
    return f"需确认的工具操作（{tool}）"


def _approval_action_summary(tool_name: str, arguments: dict[str, Any]) -> str:
    args = arguments or {}
    cmd = str(args.get("command") or args.get("cmd") or "").strip()
    if tool_name in ("sandbox.exec", "EXECUTE_SANDBOX") or str(tool_name).startswith("EXECUTE_"):
        return f"拟执行命令：{cmd}" if cmd else "拟在沙箱中执行命令（详情见参数）"
    if tool_name == "life.produce":
        return "会话要求生成该任务的清单或报告。同意后开始生成；拒绝只取消这一次，不暂停任务。"
    if tool_name == "network.request":
        return f"拟访问：{args.get('url') or args.get('query') or '未注明'}"
    if args:
        preview = ", ".join(f"{k}={v}" for k, v in list(args.items())[:4])
        return f"参数：{preview}"
    return "无额外参数"


@app.get("/api/approvals", response_model=list[ApprovalOut])
async def list_approvals(
    status: str | None = "PENDING",
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> list[ApprovalOut]:
    await _drop_builtin_life_approvals(session, user_id=user.id)
    stmt = (
        select(ApprovalRow)
        .join(GoalRow, GoalRow.id == ApprovalRow.goal_id)
        .where(GoalRow.user_id == user.id)
        .order_by(ApprovalRow.created_at.desc())
    )
    if status:
        stmt = stmt.where(ApprovalRow.status == status)
    rows = (await session.execute(stmt)).scalars().all()
    out: list[ApprovalOut] = []
    for r in rows:
        goal = await session.get(GoalRow, r.goal_id)
        task = await session.get(TaskRow, r.task_id) if r.task_id else None
        args = r.arguments or {}
        out.append(
            ApprovalOut(
                id=r.id,
                goal_id=r.goal_id,
                task_id=r.task_id,
                run_id=r.run_id,
                tool_name=r.tool_name,
                arguments=args,
                risk_level=r.risk_level,  # type: ignore[arg-type]
                reason=r.reason,
                status=ApprovalStatus(r.status),
                expires_at=r.expires_at,
                created_at=r.created_at,
                decided_at=r.decided_at,
                comment=r.comment,
                goal_title=goal.title if goal else None,
                goal_kind=getattr(goal, "kind", None) if goal else None,
                task_title=task.title if task else None,
                risk_summary=_approval_risk_summary(r.tool_name, str(r.risk_level)),
                action_summary=_approval_action_summary(r.tool_name, args),
            )
        )
    return out


@app.post("/api/approvals/{approval_id}/decide")
async def decide_approval(
    approval_id: str,
    body: ApprovalDecision,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    row = await session.get(ApprovalRow, approval_id)
    if not row:
        raise HTTPException(404, "审批不存在")
    await _owned_goal(row.goal_id, session, user)
    if row.status != ApprovalStatus.PENDING.value:
        raise HTTPException(400, "该审批已处理")
    if is_expired(row.expires_at):
        row.status = ApprovalStatus.EXPIRED.value
        await session.commit()
        raise HTTPException(400, "审批已过期")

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

    if row.tool_name == "life.produce" and (row.arguments or {}).get("action") == "produce":
        return await _decide_chat_produce(row, decision, background_tasks, session)

    mem = MemoryService(session)
    tool_zh = zh_text(row.tool_name) or row.tool_name
    action_hint = (row.reason or "")[:200]

    if decision in (ApprovalStatus.APPROVED, ApprovalStatus.EDITED_AND_APPROVED):
        await mem.write(
            row.goal_id,
            "episodic",
            f"用户已批准工具申请：{tool_zh}。内容：{action_hint or '（无摘要）'}。请按批准内容继续执行，勿再重复申请同一次操作。",
            source="approval",
            importance=0.85,
        )
        await session.commit()
        runtime = AgentRuntime(session)
        result = await runtime.resume_after_approval(row.goal_id, row.id)
        return {
            "approval_id": row.id,
            "status": row.status,
            "goal_status": GoalStatus.ACTIVE.value,
            "message": "已同意。任务将继续执行已批准的操作。",
            "result": result,
        }

    goal = await session.get(GoalRow, row.goal_id)
    if goal:
        await _stop_goal_workflow(goal, reason="approval rejected")
        goal.status = GoalStatus.PAUSED.value
        goal.open_items = list(goal.open_items or []) + [
            f"用户拒绝审批：{row.tool_name}。任务已暂停，需改方案后重新启动。"
        ]
        if row.task_id:
            task = await session.get(TaskRow, row.task_id)
            if task and task.status not in (TaskStatus.SUCCEEDED.value, TaskStatus.CANCELLED.value):
                task.status = TaskStatus.BLOCKED.value
                task.result_summary = f"用户拒绝审批：{row.tool_name}"
        await mem.write(
            row.goal_id,
            "episodic",
            f"用户拒绝工具申请：{tool_zh}。内容：{action_hint or '（无摘要）'}。"
            "勿原样重试同一操作；需改用其他方案或等待用户在对话中给出替代约束后再启动。",
            source="approval",
            importance=0.9,
        )
        await session.commit()
    return {
        "approval_id": row.id,
        "status": row.status,
        "goal_status": GoalStatus.PAUSED.value,
        "message": "已拒绝。任务已暂停；相关步骤不会继续执行。",
    }


async def _decide_chat_produce(
    row: ApprovalRow,
    decision: ApprovalStatus,
    background_tasks: BackgroundTasks,
    session: AsyncSession,
) -> dict[str, Any]:
    """会话发起的生成：同意后按对话要求写入收件箱，不改任务表单，也不暂停任务。"""
    goal = await session.get(GoalRow, row.goal_id)
    if decision in (ApprovalStatus.APPROVED, ApprovalStatus.EDITED_AND_APPROVED):
        if not goal:
            return {"approval_id": row.id, "status": row.status, "message": "任务已不存在"}
        brief = str((row.arguments or {}).get("brief") or "").strip()
        if not brief:
            session.add(
                ChatMessageRow(
                    goal_id=goal.id,
                    role="assistant",
                    content="没有从对话里整理出要求，未写入收件箱。",
                    metadata_json={"kind": "produce_approval", "approval_id": row.id},
                )
            )
            await session.commit()
            return {"approval_id": row.id, "status": row.status, "message": "缺少对话要求"}
        session.add(
            ChatMessageRow(
                goal_id=goal.id,
                role="assistant",
                content="已允许。正在按这段对话写入收件箱。",
                metadata_json={"kind": "produce_approval", "approval_id": row.id},
            )
        )
        await session.commit()
        background_tasks.add_task(_produce_chat_inbox_job, goal.id, goal.user_id, brief)
        return {
            "approval_id": row.id,
            "status": row.status,
            "goal_status": goal.status,
            "message": "已允许，开始写入收件箱。",
        }

    if goal:
        session.add(
            ChatMessageRow(
                goal_id=goal.id,
                role="assistant",
                content="已拒绝这次生成。任务没有暂停，页面上的启动和生成方案仍可直接使用。",
                metadata_json={"kind": "produce_approval", "approval_id": row.id},
            )
        )
        await session.commit()
    return {
        "approval_id": row.id,
        "status": row.status,
        "goal_status": goal.status if goal else None,
        "message": "已拒绝这次生成，任务未暂停。",
    }


@app.post("/api/approvals/{approval_id}/approve")
async def approve_approval(
    approval_id: str,
    background_tasks: BackgroundTasks,
    body: ApprovalDecision | None = None,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    payload = body or ApprovalDecision(decision=ApprovalStatus.APPROVED)
    payload.decision = ApprovalStatus.APPROVED
    return await decide_approval(approval_id, payload, background_tasks, session, user)


@app.post("/api/approvals/{approval_id}/reject")
async def reject_approval(
    approval_id: str,
    background_tasks: BackgroundTasks,
    body: ApprovalDecision | None = None,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    payload = body or ApprovalDecision(decision=ApprovalStatus.REJECTED)
    payload.decision = ApprovalStatus.REJECTED
    return await decide_approval(approval_id, payload, background_tasks, session, user)


@app.post("/api/approvals/{approval_id}/edit-and-approve")
async def edit_and_approve(
    approval_id: str,
    body: ApprovalDecision,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    if not body.modified_arguments:
        raise HTTPException(400, "需要提供修改后的参数")
    body.decision = ApprovalStatus.EDITED_AND_APPROVED
    return await decide_approval(approval_id, body, background_tasks, session, user)


@app.get("/api/goals/{goal_id}/memories", response_model=list[MemoryOut])
async def list_memories(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> list[MemoryOut]:
    await _owned_goal(goal_id, session, user)
    rows = (await session.execute(select(MemoryRow).where(MemoryRow.goal_id == goal_id))).scalars().all()
    return [
        MemoryOut(
            id=r.id,
            goal_id=r.goal_id,
            task_id=getattr(r, "task_id", None),
            namespace=getattr(r, "namespace", None),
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
async def create_memory(
    goal_id: str,
    body: MemoryCreate,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> MemoryOut:
    goal = await _owned_goal(goal_id, session, user)
    mem = MemoryService(session)
    ns = body.namespace or (getattr(goal, "life_config", None) or {}).get("memory_namespace")
    row = await mem.write(
        goal_id,
        body.layer,
        body.content,
        body.source,
        body.importance,
        body.metadata,
        task_id=body.task_id,
        namespace=ns,
    )
    await session.commit()
    await session.refresh(row)
    return MemoryOut(
        id=row.id,
        goal_id=row.goal_id,
        task_id=row.task_id,
        namespace=row.namespace,
        layer=row.layer,  # type: ignore[arg-type]
        content=row.content,
        source=row.source,
        importance=row.importance,
        metadata=row.metadata_json or {},
        created_at=row.created_at,
    )


@app.get("/api/goals/{goal_id}/artifacts", response_model=list[ArtifactOut])
async def list_artifacts(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> list[ArtifactOut]:
    await _owned_goal(goal_id, session, user)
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
async def list_evidence(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> list[EvidenceOut]:
    await _owned_goal(goal_id, session, user)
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
async def list_events(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> list[EventOut]:
    await _owned_goal(goal_id, session, user)
    rows = (
        await session.execute(select(EventRow).where(EventRow.goal_id == goal_id).order_by(EventRow.created_at.desc()))
    ).scalars().all()
    return [
        EventOut(id=r.id, goal_id=r.goal_id, kind=r.kind, message=r.message, payload=r.payload or {}, created_at=r.created_at)
        for r in rows
    ]


@app.get("/api/goals/{goal_id}/workspace")
async def workspace_files(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    await _owned_goal(goal_id, session, user)
    ws = WorkspaceService()
    return {"goal_id": goal_id, "files": ws.list_files(goal_id)}


@app.get("/api/goals/{goal_id}/workspace/file")
async def workspace_read(
    goal_id: str,
    path: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    await _owned_goal(goal_id, session, user)
    ws = WorkspaceService()
    try:
        return ws.read(goal_id, path)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/goals/{goal_id}/trace")
async def goal_trace(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    await _owned_goal(goal_id, session, user)
    mirror = get_traces().get_session(goal_id)
    # 补充 DB 事件，便于前端在跨进程时仍能看到进展
    events = (
        await session.execute(
            select(EventRow).where(EventRow.goal_id == goal_id).order_by(EventRow.created_at.desc()).limit(30)
        )
    ).scalars().all()
    runs = (
        await session.execute(select(RunRow).where(RunRow.goal_id == goal_id).order_by(RunRow.created_at.desc()).limit(5))
    ).scalars().all()
    return {
        **mirror,
        "events": [
            {"kind": e.kind, "message": e.message, "payload": e.payload or {}, "at": e.created_at.isoformat()}
            for e in events
        ],
        "runs": [
            {
                "id": r.id,
                "status": r.status,
                "agent_name": r.agent_name,
                "steps": r.steps or [],
                "error": r.error,
            }
            for r in runs
        ],
    }


@app.get("/api/observe")
async def observe_dashboard(
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    from goalos.services.observe_metrics import collect_metrics

    return await collect_metrics(session, user.id)


@app.get("/api/tools")
async def list_tools(user: UserRow = Depends(require_user)) -> list[dict[str, Any]]:
    _ = user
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
async def verify_goal(
    goal_id: str,
    session: AsyncSession = Depends(get_session),
    user: UserRow = Depends(require_user),
) -> dict[str, Any]:
    goal = await _owned_goal(goal_id, session, user)
    runtime = AgentRuntime(session)
    snapshot = await runtime._snapshot(goal)
    result = runtime.verifier.verify(snapshot)
    return result.model_dump()


def run() -> None:
    from goalos.util.asyncio_windows import run_uvicorn

    run_uvicorn("goalos.services.api.main:app", host=settings.api_host, port=settings.api_port)


if __name__ == "__main__":
    run()
