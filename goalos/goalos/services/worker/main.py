from __future__ import annotations

import asyncio
import logging
from uuid import uuid4

from sqlalchemy import select

from goalos.agent_kernel.loop import AgentRuntime
from goalos.config import settings
from goalos.db.base import SessionLocal, init_db
from goalos.db.models import GoalRow, TaskRow
from goalos.queue import redis_queue
from goalos.schemas.enums import GoalStatus, TaskStatus
from goalos.util.time import as_utc, utcnow

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("goalos.worker")
WORKER_ID = f"worker_{uuid4().hex[:8]}"


async def reclaim_expired_leases(session) -> int:
    now = utcnow()
    candidates = (
        await session.execute(
            select(TaskRow).where(
                TaskRow.status == TaskStatus.RUNNING.value,
                TaskRow.lease_expires_at.is_not(None),
            )
        )
    ).scalars().all()
    rows = [row for row in candidates if as_utc(row.lease_expires_at) and as_utc(row.lease_expires_at) < now]
    for row in rows:
        row.status = TaskStatus.READY.value
        row.lease_owner = None
        row.lease_expires_at = None
        row.retry_count = (row.retry_count or 0) + 1
        redis_queue.enqueue_task(row.id, row.goal_id, stream="goalos:queue:task_retry")
        log.info("reclaimed lease for task %s", row.id)
    if rows:
        await session.commit()
    return len(rows)


async def tick_due_life_produces(session) -> int:
    """ACTIVE 任务按 cadence 到期自动出刊；积压多期则按各时间窗补发；同区间不重复。"""
    from sqlalchemy.orm.attributes import flag_modified

    from goalos.services.cadence import (
        clear_stale_produce_job,
        due_period_windows,
        is_period_due,
        is_produce_job_running,
        resolve_cadence,
    )
    from goalos.services.life_results import produce_due_catchup

    goals = (
        await session.execute(select(GoalRow).where(GoalRow.status == GoalStatus.ACTIVE.value))
    ).scalars().all()
    n = 0
    for gid in [g.id for g in goals]:
        goal = await session.get(GoalRow, gid)
        if not goal:
            continue
        cfg = dict(goal.life_config or {})
        cfg, cleared = clear_stale_produce_job(cfg)
        if cleared:
            goal.life_config = cfg
            flag_modified(goal, "life_config")
            await session.commit()
        from goalos.life_goals.delivery import delivery_enabled

        if not delivery_enabled(goal):
            continue
        if not is_period_due(goal):
            continue
        if is_produce_job_running(cfg):
            continue
        due_n = len(due_period_windows(goal))
        cfg["produce_job"] = {
            "status": "running",
            "source": "schedule",
            "started_at": utcnow().isoformat(),
            "trigger": "worker_cadence",
            "cadence": resolve_cadence(goal),
            "due_windows": due_n,
        }
        goal.life_config = cfg
        flag_modified(goal, "life_config")
        await session.commit()
        try:
            rows = await asyncio.wait_for(produce_due_catchup(session, goal, goal.user_id), 240)
            goal = (await session.execute(select(GoalRow).where(GoalRow.id == goal.id))).scalar_one()
            cfg = dict(goal.life_config or {})
            cfg["produce_job"] = {
                "status": "done",
                "source": "schedule",
                "finished_at": utcnow().isoformat(),
                "trigger": "worker_cadence",
                "produced": len(rows),
            }
            goal.life_config = cfg
            flag_modified(goal, "life_config")
            await session.commit()
            n += len(rows)
            log.info(
                "cadence catchup ok goal=%s cadence=%s produced=%s",
                goal.id,
                resolve_cadence(goal),
                len(rows),
            )
        except Exception as exc:  # noqa: BLE001
            from goalos.observability.execution import public_error
            log.exception("cadence produce failed goal=%s", gid)
            await session.rollback()
            goal = await session.get(GoalRow, gid)
            if goal:
                cfg = dict(goal.life_config or {})
                cfg["produce_job"] = {
                    "status": "failed",
                    "source": "schedule",
                    "finished_at": utcnow().isoformat(),
                    "error": public_error(exc)[1],
                    "trigger": "worker_cadence",
                }
                goal.life_config = cfg
                flag_modified(goal, "life_config")
                await session.commit()
    return n


async def drain_task_streams(session) -> int:
    """把重试流里的消息取出来，从上次 checkpoint 继续跑失败的目标。"""
    from goalos.queue.redis_streams import STREAM_TASK_READY, STREAM_TASK_RETRY

    resumed = 0
    for stream in (STREAM_TASK_RETRY, STREAM_TASK_READY):
        for msg in redis_queue.claim_tasks(stream, WORKER_ID):
            goal_id = str(msg.get("goal_id") or "")
            try:
                goal = await session.get(GoalRow, goal_id) if goal_id else None
                if goal and goal.status == GoalStatus.FAILED.value:
                    goal.status = GoalStatus.ACTIVE.value
                    await session.commit()
                    log.info("resume goal %s from %s", goal_id, stream)
                    await AgentRuntime(session).run_goal(goal.id)
                    resumed += 1
            except Exception:  # noqa: BLE001
                log.exception("stream resume failed goal=%s", goal_id)
                await session.rollback()
            finally:
                redis_queue.ack_task(stream, str(msg.get("id") or ""))
    return resumed


async def poll_once() -> None:
    redis_queue.heartbeat(WORKER_ID)
    async with SessionLocal() as session:
        await reclaim_expired_leases(session)
        try:
            await drain_task_streams(session)
        except Exception:  # noqa: BLE001
            log.exception("drain_task_streams failed")
        try:
            await tick_due_life_produces(session)
        except Exception:  # noqa: BLE001
            log.exception("tick_due_life_produces failed")
        try:
            from goalos.services.occasion import tick_lunch_reminders, tick_trip_reminders

            await tick_trip_reminders(session)
            await tick_lunch_reminders(session)
        except Exception:  # noqa: BLE001
            log.exception("reminders failed")
        try:
            from goalos.services.learn_tick import tick_learn_daily

            await tick_learn_daily(session)
        except Exception:  # noqa: BLE001
            log.exception("tick_learn_daily failed")
        try:
            from goalos.services.daily_digest import tick_daily_digests

            await tick_daily_digests(session)
        except Exception:  # noqa: BLE001
            log.exception("tick_daily_digests failed")
        # 验收：有 Temporal 时由 Temporal Worker 执行 Goal，本进程只做租约回收 + 周期出刊
        if settings.temporal_enabled:
            return
        goals = (
            await session.execute(
                select(GoalRow).where(
                    GoalRow.status.in_(
                        [
                            GoalStatus.ACTIVE.value,
                            GoalStatus.DRAFT.value,
                        ]
                    )
                )
            )
        ).scalars().all()
        for goal in goals:
            if goal.status == GoalStatus.DRAFT.value:
                continue
            log.info("worker running goal %s", goal.id)
            runtime = AgentRuntime(session)
            try:
                result = await runtime.run_goal(goal.id)
                redis_queue.publish_goal_event(
                    goal.id,
                    {"event_type": "goal.run.finished", "goal_id": goal.id, "status": result.get("status")},
                )
                log.info("goal %s -> %s", goal.id, result.get("status"))
            except Exception:  # noqa: BLE001
                log.exception("goal %s failed", goal.id)


async def main_loop(interval: float = 5.0) -> None:
    from goalos.boot.stack_check import StackCheckError, check_stack

    try:
        await check_stack()
    except StackCheckError as exc:
        raise RuntimeError(f"Worker 验收栈未就绪: {exc}") from exc

    await init_db()
    # 重启后清掉卡在 running 的出刊状态（进程内任务已丢失）
    try:
        from sqlalchemy.orm.attributes import flag_modified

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
                log.info("cleared interrupted produce_job on %s goals", n_clear)
    except Exception:  # noqa: BLE001
        log.exception("clear interrupted produce_job failed")

    log.info(
        "GoalOS worker started id=%s interval=%ss redis=%s temporal=%s require_stack=%s",
        WORKER_ID,
        interval,
        settings.redis_enabled,
        settings.temporal_enabled,
        settings.require_stack,
    )
    while True:
        await poll_once()
        await asyncio.sleep(interval)


def run() -> None:
    from goalos.util.asyncio_windows import run_async

    run_async(main_loop())


if __name__ == "__main__":
    run()
