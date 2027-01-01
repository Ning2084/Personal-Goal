"""每天为进行中的长期目标投递一条重点；到本周截止日请人验收。"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from goalos.life_goals.delivery import result_kind
from goalos.db.models import GoalRow, LifeResultRow
from goalos.services.life_results import inbox_summary_line
from goalos.services.task_document import sync_study
from goalos.life_goals.learn_pipeline import (
    SH_TZ,
    daily_focus_enabled,
    ensure_study,
    focus_for_today,
    mark_focus_sent,
    open_focus,
    plan_finished,
    roll_open_week,
)
from goalos.llm.deepseek import get_deepseek_client
from goalos.schemas.enums import GoalStatus

log = logging.getLogger("goalos.learn")


async def tick_learn_daily(session: AsyncSession, *, now: datetime | None = None) -> int:
    moment = (now or datetime.now(SH_TZ)).astimezone(SH_TZ)
    today = moment.date()
    goals = (
        await session.execute(
            select(GoalRow).where(
                GoalRow.kind == "learn_tech",
                GoalRow.status.in_((GoalStatus.ACTIVE.value, GoalStatus.WAITING_USER.value)),
            )
        )
    ).scalars().all()
    sent = 0
    for goal in goals:
        from goalos.life_goals.delivery import delivery_enabled
        if goal.clarifying_questions or not delivery_enabled(goal):
            continue
        cfg = dict(goal.life_config or {})
        study = roll_open_week(await ensure_study(goal, get_deepseek_client()), today)
        sync_study(cfg, study)
        if plan_finished(study):
            goal.status = GoalStatus.COMPLETED.value
            goal.life_config = cfg
            flag_modified(goal, "life_config")
            await session.commit()
            continue
        prefs = (goal.life_config or {}).get("preferences") if isinstance(goal.life_config, dict) else {}
        if not daily_focus_enabled(prefs if isinstance(prefs, dict) else {}) or not delivery_enabled(goal):
            goal.life_config = cfg
            flag_modified(goal, "life_config")
            await session.commit()
            continue
        focus = open_focus(study, today)
        body = focus_for_today(study, today)
        if not focus or not body:
            goal.life_config = cfg
            flag_modified(goal, "life_config")
            await session.commit()
            continue
        title = f"学习重点_{moment.year}.{moment.month}.{moment.day}"
        existing = (
            await session.execute(
                select(LifeResultRow).where(LifeResultRow.goal_id == goal.id, LifeResultRow.title == title)
            )
        ).scalar_one_or_none()
        if existing:
            goal.life_config = cfg
            flag_modified(goal, "life_config")
            await session.commit()
            continue
        mark_focus_sent(study, focus)
        cfg["study"] = study
        session.add(
            LifeResultRow(
                user_id=goal.user_id,
                goal_id=goal.id,
                kind=result_kind(goal),
                title=title,
                summary=inbox_summary_line(body.split("\n", 1)[0]),
                body=body,
            )
        )
        goal.life_config = cfg
        flag_modified(goal, "life_config")
        await session.commit()
        from goalos.services.mailer import deliver_mailbox

        await deliver_mailbox(session, user_id=goal.user_id, goal=goal, subject=title, text=body)
        sent += 1
        log.info("learn focus goal=%s title=%s", goal.id, title)
    return sent
