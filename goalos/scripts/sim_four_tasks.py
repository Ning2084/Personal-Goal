"""创建其余四类生活任务并各模拟出刊一期。"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from goalos.db.base import SessionLocal, init_db
from goalos.db.models import GoalRow, UserRow, WorkspaceRow
from goalos.life_goals.catalog import default_life_config, get_profile
from goalos.schemas.enums import GoalStatus
from goalos.services.cadence import ensure_schedule_anchor
from goalos.services.life_results import produce_period_result
from goalos.util.asyncio_windows import run_async

SPECS = [
    {
        "kind": "media_reco",
        "title": "影视推荐",
        "description": "每两个月推荐电影与电视剧：大众热点一条轨，小众有看点一条轨。排除恐怖片；喜欢悬疑与科幻。",
        "preferences": {
            "media_types": ["电影", "电视剧"],
            "genres": ["悬疑", "科幻"],
            "avoid_genres": ["恐怖"],
            "cadence": "bimonthly",
            "reco_count": 4,
        },
    },
    {
        "kind": "novel_reco",
        "title": "小说推荐",
        "description": "每季度推荐小说。偏好科幻、推理；不喜欢无脑爽文。篇幅中长篇；只要书目与理由，不要正文。",
        "preferences": {
            "genres": ["科幻", "推理"],
            "length_pref": "中长篇",
            "language": "中文",
            "cadence": "quarterly",
            "reco_count": 4,
        },
    },
    {
        "kind": "trip_plan",
        "title": "旅游规划",
        "description": "2026年1月1日上午两名成人从北京出发去大连游玩三天，1月4日上午返程。需要多种出行方式、酒店比价与可调整路线。",
        "preferences": {
            "origin": "北京",
            "destination": "大连",
            "depart_at": "2026-01-01 上午",
            "return_at": "2026-01-04 上午",
            "party_size": "2",
            "budget_cny": "6000",
            "interests": ["海边", "美食"],
            "cadence": "event",
        },
    },
    {
        "kind": "dining_reco",
        "title": "饭馆推荐",
        "description": "北京中关村附近 5 公里内，2 人，11 点左右吃午饭。给性价比与味道优先两套方案。",
        "preferences": {
            "location": "北京中关村",
            "party_size": "2",
            "meal_slot": "午餐",
            "radius_km": "5",
            "cuisine_prefs": ["家常菜", "面食"],
            "cadence": "on_demand",
        },
    },
]


async def _ensure_goal(session, user: UserRow, spec: dict) -> GoalRow:
    row = (
        await session.execute(
            select(GoalRow).where(
                GoalRow.user_id == user.id,
                GoalRow.kind == spec["kind"],
                GoalRow.title == spec["title"],
            )
        )
    ).scalar_one_or_none()
    if row:
        row.status = GoalStatus.ACTIVE.value
        cfg = dict(row.life_config or {})
        prefs = dict(cfg.get("preferences") or {})
        prefs.update(spec["preferences"])
        cfg["preferences"] = prefs
        cfg["cadence"] = spec["preferences"].get("cadence") or cfg.get("cadence")
        row.life_config = cfg
        if not cfg.get("schedule_anchor"):
            row.life_config = ensure_schedule_anchor(row)
        flag_modified(row, "life_config")
        await session.commit()
        await session.refresh(row)
        return row

    profile = get_profile(spec["kind"])
    ws = WorkspaceRow(root_path="")
    session.add(ws)
    await session.flush()
    cfg = default_life_config(profile.kind)
    cfg["preferences"] = spec["preferences"]
    cfg["cadence"] = spec["preferences"].get("cadence") or profile.default_cadence
    cfg["schedule_anchor"] = datetime.now(timezone.utc).isoformat()
    goal = GoalRow(
        user_id=user.id,
        workspace_id=ws.id,
        kind=spec["kind"],
        title=spec["title"],
        description=spec["description"],
        status=GoalStatus.ACTIVE.value,
        life_config=cfg,
        deliverables=list(profile.deliverables),
        acceptance_criteria=list(profile.acceptance_criteria),
        clarifying_questions=[],
    )
    session.add(goal)
    await session.commit()
    await session.refresh(goal)
    return goal


async def main() -> None:
    await init_db()
    async with SessionLocal() as session:
        user = (await session.execute(select(UserRow).order_by(UserRow.created_at.asc()))).scalars().first()
        if not user:
            raise SystemExit("没有用户，请先注册登录")
        print(f"user={user.id} {user.email}")
        for spec in SPECS:
            goal = await _ensure_goal(session, user, spec)
            print(f"produce {spec['kind']} {goal.id}")
            row = await produce_period_result(session, goal, user.id, source="manual")
            if row is None:
                print(f"  skipped duplicate window title for {goal.id}")
            else:
                print(f"  inbox {row.id} {row.title}")
                print(f"  summary {row.summary[:80]}")


if __name__ == "__main__":
    run_async(main())
