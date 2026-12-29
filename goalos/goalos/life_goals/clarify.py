"""创建生活任务时，必填项已在偏好或描述里就不再追问。"""

from __future__ import annotations

from typing import Any

from goalos.schemas.enums import GoalStatus

FIELD_HINTS: dict[str, str] = {
    "topics": "请选择关注主题（如金融/粮食安全/房价/AI）",
    "sources": "请确认官方来源（新闻联播/新华社等）",
    "media_types": "请选择影视类型（电影/电视剧）",
    "genres": "请填写偏好题材",
    "origin": "请填写出发城市",
    "destination": "请填写抵达城市",
    "depart_at": "请填写出发时间，精确到小时",
    "return_at": "请填写返程时间，精确到小时",
    "party_size": "请填写出行/用餐人数",
    "budget_cny": "请填写总预算",
    "follow_reminders": "请选择是否开启出行提醒",
    "location": "请填写当前地点或定位",
    "meal_slot": "请确认餐次（午饭/晚饭）与大致时间",
    "goal_text": "请填写目标",
    "week_count": "请填写周数",
}

# 描述由中文标签拼成，用这些词判断该字段已经写过
FIELD_MARKERS: dict[str, tuple[str, ...]] = {
    "topics": ("关注主题", "关注", "主题"),
    "sources": ("官方来源", "新华社", "新闻联播", "来源"),
    "media_types": ("影视类型", "电影", "电视剧", "影视"),
    "genres": ("偏好题材", "题材"),
    "origin": ("出发城市",),
    "destination": ("抵达城市", "目的地"),
    "depart_at": ("出发时间",),
    "return_at": ("返程时间",),
    "party_size": ("人数", "人", "两位", "两名"),
    "budget_cny": ("总预算", "预算"),
    "follow_reminders": ("出行提醒",),
    "location": ("当前位置", "商圈", "地点", "已定位"),
    "meal_slot": ("餐次", "午饭", "晚饭", "中饭", "午餐", "晚餐"),
    "goal_text": ("目标",),
    "week_count": ("周数", "几周"),
}


def preference_filled(prefs: dict[str, Any] | None, field: str) -> bool:
    if not isinstance(prefs, dict) or field not in prefs:
        return False
    raw = prefs.get(field)
    if raw is None:
        return False
    if isinstance(raw, str):
        return bool(raw.strip())
    if isinstance(raw, (list, tuple)):
        return any(str(x).strip() and str(x).strip() != "其他" for x in raw)
    return True


def field_already_answered(field: str, *, description: str, prefs: dict[str, Any] | None) -> bool:
    if preference_filled(prefs, field):
        return True
    desc = description or ""
    return any(marker in desc for marker in FIELD_MARKERS.get(field, ()))


def missing_clarifications(
    required_fields: tuple[str, ...] | list[str],
    *,
    description: str,
    prefs: dict[str, Any] | None,
) -> list[str]:
    out: list[str] = []
    for field in required_fields:
        hint = FIELD_HINTS.get(field)
        if not hint or hint in out:
            continue
        if field_already_answered(field, description=description, prefs=prefs):
            continue
        out.append(hint)
    return out


def clear_satisfied_questions(goal: Any) -> bool:
    """已填写的必填项不再留在待补充列表里。有变更返回 True。"""
    questions = list(getattr(goal, "clarifying_questions", None) or [])
    if not questions:
        return False
    cfg = getattr(goal, "life_config", None) or {}
    prefs = cfg.get("preferences") if isinstance(cfg, dict) else None
    kind = getattr(goal, "kind", None) or (cfg.get("kind") if isinstance(cfg, dict) else None)
    required: list[str] = []
    if kind:
        try:
            from goalos.life_goals.catalog import get_profile

            required = list(get_profile(kind).required_fields)
        except ValueError:
            required = []
    description = getattr(goal, "description", "") or ""
    drop = {
        FIELD_HINTS[field]
        for field in required
        if field in FIELD_HINTS and field_already_answered(field, description=description, prefs=prefs)
    }
    current_hints = {FIELD_HINTS[field] for field in required if field in FIELD_HINTS}
    drop.update(q for q in questions if q in FIELD_HINTS.values() and q not in current_hints)
    kept = [q for q in questions if q not in drop]
    if kept == questions:
        return False
    goal.clarifying_questions = kept
    if not kept and getattr(goal, "status", None) == GoalStatus.WAITING_USER.value:
        goal.status = GoalStatus.DRAFT.value
    return True
