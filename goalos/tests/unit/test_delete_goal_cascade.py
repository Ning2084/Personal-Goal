"""删除任务须级联清理任务记录与任务信息。"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from goalos.db.base import SessionLocal, init_db
from goalos.db.models import (
    ChatMessageRow,
    GoalRow,
    LifeResultRow,
    TaskRow,
    ToolCallRow,
    WorkspaceRow,
)
from goalos.services.api.main import _delete_goal_cascade
from goalos.workspace.service import WorkspaceService


@pytest.mark.asyncio
async def test_delete_goal_cascade_removes_records_and_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("GOALOS_WORKSPACE_ROOT", str(tmp_path))
    # re-bind settings if needed
    from goalos import config as cfg

    monkeypatch.setattr(cfg.settings, "workspace_root", tmp_path)

    await init_db()
    async with SessionLocal() as session:
        ws = WorkspaceRow(root_path=str(tmp_path / "ws"))
        session.add(ws)
        await session.flush()
        goal = GoalRow(
            user_id="usr_test",
            workspace_id=ws.id,
            kind="news_brief",
            title="待删任务",
            description="d",
            status="ACTIVE",
        )
        session.add(goal)
        await session.flush()
        ws.goal_id = goal.id
        session.add(TaskRow(goal_id=goal.id, title="子任务1"))
        session.add(ToolCallRow(goal_id=goal.id, tool_name="search.web"))
        session.add(
            ChatMessageRow(goal_id=goal.id, role="user", content="hello")
        )
        session.add(
            LifeResultRow(
                user_id="usr_test",
                goal_id=goal.id,
                kind="news_brief",
                title="一期",
                summary="s",
                body="b",
            )
        )
        await session.commit()
        gid = goal.id
        wid = ws.id

    WorkspaceService(root=tmp_path).ensure(gid)
    assert (tmp_path / gid).exists()

    async with SessionLocal() as session:
        await _delete_goal_cascade(session, gid)
        await session.commit()

    async with SessionLocal() as session:
        assert await session.get(GoalRow, gid) is None
        assert await session.get(WorkspaceRow, wid) is None
        assert (await session.execute(select(TaskRow).where(TaskRow.goal_id == gid))).scalars().first() is None
        assert (
            await session.execute(select(ToolCallRow).where(ToolCallRow.goal_id == gid))
        ).scalars().first() is None
        assert (
            await session.execute(select(ChatMessageRow).where(ChatMessageRow.goal_id == gid))
        ).scalars().first() is None
        assert (
            await session.execute(select(LifeResultRow).where(LifeResultRow.goal_id == gid))
        ).scalars().first() is None

    assert not (tmp_path / gid).exists()
