"""创建生活任务时，必填项已在偏好或描述里就不再追问。"""

from __future__ import annotations

import re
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
    "language": "请确认主要语言",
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


def stated_week_count(text: str) -> int | None:
    """原文里的「8周」是周期。跳过「第1周」这种周次。"""
    nums: list[int] = []
    for found in re.finditer(r"(\d+)\s*周", text or ""):
        prefix = (text or "")[max(0, found.start() - 2) : found.start()]
        if "第" in prefix:
            continue
        count = int(found.group(1))
        if 2 <= count <= 24:
            nums.append(count)
    return nums[-1] if nums else None


def stated_language(text: str) -> str | None:
    low = (text or "").lower()
    for name, label in (
        ("typescript", "TypeScript"),
        ("javascript", "JavaScript"),
        ("python", "Python"),
        ("java", "Java"),
        ("rust", "Rust"),
        ("golang", "Go"),
        ("go语言", "Go"),
    ):
        if name in low:
            return label
    return None


def absorb_stated(description: str, prefs: dict[str, Any] | None) -> dict[str, Any]:
    """把用户已经写明的周期、目标和语言收进偏好，后面不再追问。"""
    stored = dict(prefs or {})
    text = (description or "").strip()
    weeks = stated_week_count(text)
    if weeks and not stored.get("week_count"):
        stored["week_count"] = weeks
    if text and not str(stored.get("goal_text") or "").strip():
        stored["goal_text"] = text[:80]
        stored["tech_name"] = stored["goal_text"]
    lang = stated_language(text)
    if lang and not str(stored.get("language") or "").strip():
        stored["language"] = lang
    return stored


def field_already_answered(field: str, *, description: str, prefs: dict[str, Any] | None) -> bool:
    if preference_filled(prefs, field):
        return True
    desc = description or ""
    if field == "week_count" and stated_week_count(desc):
        return True
    if field == "language" and stated_language(desc):
        return True
    return any(marker in desc for marker in FIELD_MARKERS.get(field, ()))


def holds_generation(questions: list[str] | None, *, confirm: str | None = None) -> bool:
    """必填项还没确认时，清单和正文都不能先生成。"""
    if (confirm or "").strip():
        return False
    return bool(questions)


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


def field_for_question(question: str, value: str = "") -> str | None:
    ask = (question or "").strip()
    for field, hint in FIELD_HINTS.items():
        if ask and (ask == hint or hint in ask or ask in hint):
            return field
    if "关注主题" in ask or "主题" in ask:
        return "topics"
    if "影视类型" in ask:
        return "media_types"
    if "题材" in ask:
        return "genres"
    if "篇幅" in ask:
        return "length_pref"
    if "出发" in ask:
        return "origin"
    if "抵达" in ask or "目的地" in ask:
        return "destination"
    if "地点" in ask or "定位" in ask:
        return "location"
    if "餐次" in ask or "午饭" in ask or "晚饭" in ask:
        return "meal_slot"
    if "推送周期" in ask or "更新周期" in ask:
        return "cadence"
    if "内容语言" in ask:
        return "content_language"
    if "地域" in ask:
        return "region"
    if "周" in ask or re.fullmatch(r"\d+\s*周", (value or "").strip()):
        return "week_count"
    if "人数" in ask or re.fullmatch(r"\d+\s*[人位]", (value or "").strip()):
        return "party_size"
    if "预算" in ask:
        return "budget_cny"
    if "语言" in ask:
        return "language"
    if "目标" in ask:
        return "goal_text"
    return None


def _swap_week_count(text: str, count: str) -> str:
    changed = False

    def repl(found: re.Match[str]) -> str:
        nonlocal changed
        prefix = text[max(0, found.start() - 2) : found.start()]
        if "第" in prefix:
            return found.group(0)
        changed = True
        return f"{count}周"

    updated = re.sub(r"\d+\s*周", repl, text or "")
    if changed:
        return updated
    base = (text or "").rstrip()
    return f"{base}\n周数：{count}周".strip()


def apply_confirmed(prefs: dict[str, Any] | None, description: str, question: str, value: str, *, key: str | None = None) -> tuple[dict[str, Any], str]:
    """把 interrupt 确认写进生成真正读取的偏好和描述，不用旁白代替。"""
    stored = dict(prefs or {})
    text = description or ""
    raw = (value or "").strip()
    if not raw or raw == "无偏好":
        return stored, text
    field = key or field_for_question(question, raw)
    if field == "week_count":
        found = re.search(r"(\d+)", raw)
        if not found:
            return stored, text
        count = found.group(1)
        stored["week_count"] = int(count)
        return stored, _swap_week_count(text, count)
    if field == "party_size":
        found = re.search(r"(\d+)", raw)
        if found:
            stored["party_size"] = int(found.group(1))
            if re.search(r"\d+\s*[人位]", text):
                text = re.sub(r"\d+\s*[人位]", f"{found.group(1)}人", text, count=1)
            else:
                text = f"{text.rstrip()}\n人数：{found.group(1)}人".strip()
            return stored, text
    if field == "budget_cny":
        found = re.search(r"(\d+)", raw)
        if found:
            stored["budget_cny"] = int(found.group(1))
        else:
            stored["budget_cny"] = raw
        if "预算" in text:
            text = re.sub(r"预算[:：]?\s*\d+\s*[元块]?", f"预算：{raw}", text, count=1)
        else:
            text = f"{text.rstrip()}\n预算：{raw}".strip()
        return stored, text
    if field == "goal_text":
        stored["goal_text"] = raw
        stored["tech_name"] = raw
        return stored, text
    if field == "language":
        stored["language"] = raw
        if raw.lower() not in text.lower():
            text = f"{text.rstrip()}\n语言：{raw}".strip()
        return stored, text
    if field == "content_language":
        stored["language"] = raw
        return stored, text
    if field == "cadence":
        stored["cadence"] = {
            "每周": "weekly",
            "每两周": "biweekly",
            "每月": "monthly",
            "每两月": "bimonthly",
            "每季度": "quarterly",
            "每半年": "semiannual",
            "每天": "daily",
            "按需": "on_demand",
            "按这次行程": "event",
            "工作日午餐": "weekday_lunch",
        }.get(raw, raw)
        return stored, text
    if field == "region":
        stored["region"] = raw
        return stored, text
    if field:
        stored[field] = raw
        label = FIELD_HINTS.get(field, question).replace("请填写", "").replace("请选择", "").replace("请确认", "")
        if label and label in text:
            text = re.sub(rf"{re.escape(label)}[:：]?\s*\S+", f"{label}：{raw}", text, count=1)
        else:
            text = f"{text.rstrip()}\n{label}：{raw}".strip()
    return stored, text


def bind_request(text: str, question: str, value: str) -> str:
    """模型看到的用户请求本身带上确认值，而不是系统提示里的一句附言。"""
    _, bound = apply_confirmed({}, text, question, value)
    return bound.strip() or (text or "").strip()


def reply_uses_confirmed(reply: str, question: str, value: str) -> bool:
    raw = (value or "").strip()
    if not raw or raw == "无偏好":
        return True
    compact = re.sub(r"\s+", "", reply or "")
    field = field_for_question(question, raw)
    if field == "week_count":
        found = re.search(r"(\d+)", raw)
        if not found:
            return re.sub(r"\s+", "", raw) in compact
        count = found.group(1)
        words = {"1": "一", "2": "二", "3": "三", "4": "四", "5": "五", "6": "六", "7": "七", "8": "八", "9": "九", "10": "十", "12": "十二"}
        return f"{count}周" in compact or f"{words.get(count, '')}周" in compact
    if field == "party_size":
        found = re.search(r"(\d+)", raw)
        return bool(found and f"{found.group(1)}人" in compact)
    needle = re.sub(r"\s+", "", raw)
    return bool(needle) and needle[:24] in compact


def recommend_for(question: str, corpus: str) -> dict[str, Any]:
    """必要信息至少两条：一条取当前内容里的实际值，没有就给系统默认。"""
    text = corpus or ""
    ask = question or ""
    if "周" in ask:
        tagged = re.search(r"(\d+)\s*周(?=\s*(?:做出|完成|计划|内|每周))", text)
        nums: list[int] = []
        for found in re.finditer(r"(\d+)\s*周", text):
            prefix = text[max(0, found.start() - 2) : found.start()]
            if "第" in prefix:
                continue
            count = int(found.group(1))
            if 2 <= count <= 24:
                nums.append(count)
        picked = tagged.group(1) if tagged else (str(max(nums)) if nums else "")
        if picked:
            return {"title": f"{picked}周", "detail": f"当前内容里写的是 {picked} 周", "value": f"{picked}周", "recommended": True}
        return {"title": "8周", "detail": "未写明时按 8 周安排", "value": "8周", "recommended": True}
    if "人数" in ask:
        found = re.search(r"(\d+)\s*(?:人|位)", text)
        if found:
            n = found.group(1)
            return {"title": f"{n}人", "detail": f"当前内容里写的是 {n} 人", "value": f"{n}人", "recommended": True}
        return {"title": "2人", "detail": "未写明时按 2 人", "value": "2人", "recommended": True}
    if "预算" in ask:
        found = re.search(r"(\d+)\s*(?:元|块)", text)
        if found:
            n = found.group(1)
            return {"title": f"{n}元", "detail": f"当前内容里写的是 {n} 元", "value": f"{n}元", "recommended": True}
        return {"title": "按现有预算", "detail": "未写明金额时沿用已有说法", "value": "按现有预算", "recommended": True}
    line = next((part.strip() for part in text.splitlines() if part.strip() and not part.strip().startswith("请填写")), "")
    if line:
        short = line[:18]
        return {"title": short, "detail": "按当前内容里已经写明的说法", "value": line[:80], "recommended": True}
    return {"title": "沿用当前内容", "detail": "按已经写在对话里的说法", "value": "按当前内容", "recommended": True}


def clear_satisfied_questions(goal: Any) -> bool:
    """已填写的必填项不再留在待补充列表里。有变更返回 True。"""
    questions = list(getattr(goal, "clarifying_questions", None) or [])
    if not questions or (getattr(goal, "life_config", None) or {}).get("interrupts_ready"):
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
