"""四层记忆约定：偏好在 life_config，语义/程序/情景供下次对话取回，工作记忆只记本轮。"""

from __future__ import annotations

import json

from sqlalchemy.ext.asyncio import AsyncSession

from goalos.db.models import GoalRow
from goalos.memory.service import MemoryService

RECALL_LAYERS = ("semantic", "procedural", "episodic")


def _namespace(goal: GoalRow) -> str | None:
    return (goal.life_config or {}).get("memory_namespace")


async def remember_preferences(session: AsyncSession, goal: GoalRow) -> None:
    prefs = (goal.life_config or {}).get("preferences") or {}
    cadence = prefs.get("cadence") or (goal.life_config or {}).get("cadence") or ""
    mem = MemoryService(session)
    ns = _namespace(goal)
    await mem.write(
        goal.id,
        "semantic",
        f"稳定偏好 kind={goal.kind} {json.dumps(prefs, ensure_ascii=False)[:800]}",
        source="preference",
        importance=0.9,
        namespace=ns,
    )
    await mem.write(
        goal.id,
        "procedural",
        f"执行约定 kind={goal.kind} cadence={cadence}。先取回语义偏好和情景记录，核验通过后再出刊。",
        source="procedure",
        importance=0.8,
        namespace=ns,
    )


async def remember_episode(session: AsyncSession, goal: GoalRow, content: str) -> None:
    await MemoryService(session).write(
        goal.id,
        "episodic",
        content[:800],
        source="publication",
        importance=0.6,
        namespace=_namespace(goal),
    )


async def note_working(session: AsyncSession, goal: GoalRow, content: str) -> None:
    text = (content or "").strip()
    if not text:
        return
    await MemoryService(session).write(
        goal.id,
        "working",
        text[:500],
        source="turn",
        importance=0.2,
        namespace=_namespace(goal),
    )
