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


async def poll_once() -> None:
    redis_queue.heartbeat(WORKER_ID)
    async with SessionLocal() as session:
        await reclaim_expired_leases(session)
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
    await init_db()
    log.info(
        "GoalOS worker started id=%s interval=%ss redis=%s temporal=%s",
        WORKER_ID,
        interval,
        settings.redis_enabled,
        settings.temporal_enabled,
    )
    while True:
        await poll_once()
        await asyncio.sleep(interval)


def run() -> None:
    asyncio.run(main_loop())


if __name__ == "__main__":
    run()
