"""每日小结：两三句写进收件箱。开关在用户 preferences.daily_summary。"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from goalos.db.models import ChatMessageRow, EventRow, GoalRow, LifeResultRow, UserRow
from goalos.services.life_results import inbox_summary_line
from goalos.queue.redis_streams import redis_queue

log = logging.getLogger("goalos.digest")
SH_TZ = ZoneInfo("Asia/Shanghai")


def _sentences(parts: list[str]) -> str:
    cleaned = [p.strip().rstrip("。") for p in parts if p and p.strip()]
    if not cleaned:
        return "今天没有新的任务操作。"
    text = "。".join(cleaned[:3])
    if not text.endswith("。"):
        text += "。"
    return text


async def tick_daily_digests(session: AsyncSession, *, now: datetime | None = None) -> int:
    moment = (now or datetime.now(SH_TZ)).astimezone(SH_TZ)
    if moment.hour < 20:
        return 0
    day_key = moment.date().isoformat()
    start = datetime(moment.year, moment.month, moment.day, tzinfo=SH_TZ).astimezone(timezone.utc)
    users = (await session.execute(select(UserRow))).scalars().all()
    sent = 0
    for user in users:
        prefs = user.preferences or {}
        if not isinstance(prefs, dict) or not prefs.get("daily_summary"):
            continue
        claim = f"goalos:digest:{user.id}:{day_key}"
        if not redis_queue.claim_once(claim, 60 * 60 * 36):
            continue
        title = f"每日小结_{moment.year}.{moment.month}.{moment.day}"
        legacy = f"每日总结_{moment.year}.{moment.month}.{moment.day}"
        existing = (
            await session.execute(
                select(LifeResultRow).where(
                    LifeResultRow.user_id == user.id,
                    LifeResultRow.title.in_((title, legacy)),
                )
            )
        ).scalar_one_or_none()
        if existing:
            continue
        goals = (
            await session.execute(select(GoalRow).where(GoalRow.user_id == user.id))
        ).scalars().all()
        goal_ids = [g.id for g in goals]
        created = [g.title for g in goals if g.created_at and g.created_at >= start]
        results = []
        events = []
        chats = 0
        if goal_ids:
            results = (
                await session.execute(
                    select(LifeResultRow).where(
                        LifeResultRow.user_id == user.id,
                        LifeResultRow.created_at >= start,
                        LifeResultRow.kind.notin_(("daily_digest", "email_only")),
                    )
                )
            ).scalars().all()
            events = (
                await session.execute(
                    select(EventRow).where(EventRow.goal_id.in_(goal_ids), EventRow.created_at >= start)
                )
            ).scalars().all()
            chats = len(
                (
                    await session.execute(
                        select(ChatMessageRow).where(
                            ChatMessageRow.goal_id.in_(goal_ids),
                            ChatMessageRow.role == "user",
                            ChatMessageRow.created_at >= start,
                        )
                    )
                ).scalars().all()
            )
        parts: list[str] = []
        if created:
            parts.append(f"新建了任务「{'、'.join(created[:3])}」")
        if results:
            parts.append(f"收件箱新到 {len(results)} 条结果，包括「{results[0].title}」")
        if chats:
            parts.append(f"在任务对话里发了 {chats} 条消息")
        if events and len(parts) < 3:
            parts.append(f"系统记下 {len(events)} 条任务动态")
        body = _sentences(parts)
        session.add(
            LifeResultRow(
                user_id=user.id,
                goal_id=f"digest:{user.id}",
                kind="daily_digest",
                title=title,
                summary=inbox_summary_line(body),
                body=body,
            )
        )
        await session.commit()
        from goalos.services.mailer import deliver_mailbox

        await deliver_mailbox(session, user_id=user.id, goal=None, subject=title, text=body)
        sent += 1
        log.info("daily digest user=%s", user.id)
    return sent
