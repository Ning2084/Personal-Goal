"""独立的推送确认状态，不写入对话正文或文档。"""

from __future__ import annotations

from typing import Any

_CADENCE = {
    "weekly": "每周",
    "biweekly": "每两周",
    "monthly": "每月",
    "bimonthly": "每两月",
    "quarterly": "每季度",
    "semiannual": "每半年",
    "daily": "每天",
    "on_demand": "按需",
    "event": "这次行程",
    "weekday_lunch": "工作日午餐",
}

_KINDS = {"news_brief", "media_reco", "novel_reco", "trip_plan", "dining_reco", "learn_tech"}


def _prefs(goal: Any) -> dict[str, Any]:
    cfg = getattr(goal, "life_config", None) or {}
    prefs = cfg.get("preferences") if isinstance(cfg, dict) else {}
    return prefs if isinstance(prefs, dict) else {}


def _text(value: Any, fallback: str) -> str:
    if isinstance(value, list):
        parts = [str(item).strip() for item in value if str(item).strip() and str(item).strip() != "其他"]
        return "、".join(parts) if parts else fallback
    raw = str(value or "").strip()
    return raw or fallback


def _cadence(goal: Any, prefs: dict[str, Any]) -> str:
    cfg = getattr(goal, "life_config", None) or {}
    raw = str(prefs.get("cadence") or (cfg.get("cadence") if isinstance(cfg, dict) else "") or "").strip()
    return _CADENCE.get(raw, raw)


def plan_copy(goal: Any) -> tuple[str, str] | None:
    """返回卡片提问与计划摘要。参数没确认齐就先不问。"""
    kind = getattr(goal, "kind", None) or ""
    if kind not in _KINDS:
        return None
    prefs = _prefs(goal)
    cadence = _cadence(goal, prefs)
    title = str(getattr(goal, "title", None) or "").strip() or "这个任务"
    if kind == "news_brief":
        region = _text(prefs.get("region"), "")
        topics = _text(prefs.get("topics"), "")
        if not region or not topics or not cadence:
            return None
        summary = f"按{cadence}主动发送{region}、关注{topics}的新闻报道。"
        ask = f"要开始{cadence}发送{region}的「{topics}」新闻报道吗？"
    elif kind == "media_reco":
        media = _text(prefs.get("media_types"), "")
        genres = _text(prefs.get("genres"), "")
        if not media or not genres or not cadence:
            return None
        summary = f"按{cadence}主动推荐{media}，题材是{genres}。"
        ask = f"要{cadence}发送{genres}{media}推荐吗？"
    elif kind == "novel_reco":
        genres = _text(prefs.get("genres"), "")
        length = _text(prefs.get("length_pref"), "")
        if not genres or not length or not cadence:
            return None
        summary = f"按{cadence}主动推荐{length}的{genres}小说。"
        ask = f"要{cadence}发送{genres}小说书单吗？"
    elif kind == "trip_plan":
        origin = _text(prefs.get("origin"), "")
        dest = _text(prefs.get("destination"), "")
        party = _text(prefs.get("party_size"), "").rstrip("人")
        if not origin or not dest:
            return None
        summary = f"按{origin}到{dest}{('、' + party + '人') if party else ''}的行程，在节点主动提醒。"
        ask = "要在行程期间每天发送天气与预约提醒吗？"
    elif kind == "dining_reco":
        place = _text(prefs.get("location"), "")
        meal = _text(prefs.get("meal_slot"), "")
        party = _text(prefs.get("party_size"), "").rstrip("人")
        if not place or not meal:
            return None
        summary = f"按{place}、{meal}{('、' + party + '人') if party else ''}主动再推荐饭馆。"
        ask = f"要在工作日的{meal}前发送用餐提醒吗？"
    else:
        weeks = _text(prefs.get("week_count"), "")
        lang = _text(prefs.get("language"), "")
        if not weeks:
            return None
        summary = f"按{weeks}周{('、' + lang) if lang else ''}推进「{title}」，每天主动发当天重点。"
        ask = "要每天发送本周的任务重点吗？"
    return ask, summary


def delivery_enabled(goal: Any) -> bool:
    cfg = getattr(goal, "life_config", None) or {}
    delivery = cfg.get("delivery") if isinstance(cfg, dict) else None
    return isinstance(delivery, dict) and delivery.get("enabled") is True


def sync_schedule_flags(goal: Any, enabled: bool) -> None:
    """关掉计划时，顺手关掉这条任务上已有的主动提醒开关。"""
    cfg = dict(getattr(goal, "life_config", None) or {})
    prefs = dict(cfg.get("preferences") or {}) if isinstance(cfg.get("preferences"), dict) else {}
    kind = getattr(goal, "kind", None) or ""
    if kind == "learn_tech":
        prefs["daily_focus"] = bool(enabled)
    if kind == "dining_reco" and enabled:
        cfg["cadence"] = "weekday_lunch"
    if kind == "trip_plan":
        prefs["follow_reminders"] = "开启" if enabled else "关闭"
    cfg["preferences"] = prefs
    goal.life_config = cfg


def offer_delivery(goal: Any) -> None:
    cfg = dict(goal.life_config or {})
    current = cfg.get("delivery") or {}
    if current.get("enabled") is not None or current.get("pending"):
        return
    copied = plan_copy(goal)
    if copied:
        ask, summary = copied
        cfg["delivery"] = dict(stage="consent", pending=True, enabled=None, summary=summary, ask=ask)
        goal.life_config = cfg


CHANNELS = {"inbox": "当前项目收件箱", "email": "用户邮箱", "both": "两个都发送"}


def configure_delivery(goal, enabled, channel=None, *, mail_ready=False):
    from datetime import datetime, timezone

    cfg = dict(goal.life_config or {})
    current = dict(cfg.get("delivery") or {})
    if type(enabled) is not bool or (channel is not None and (not isinstance(channel, str) or channel not in CHANNELS)):
        raise ValueError("请选择有效的推送方式")
    if enabled:
        if goal.clarifying_questions or not current.get("ask") or not cfg.get("document"):
            raise ValueError("请先完成任务内容生成")
        if channel is None:
            current.update(enabled=None, pending=True, stage="channel")
        else:
            if current.get("stage") != "channel":
                raise ValueError("请先确认开启周期推送")
            if channel in {"email", "both"} and not mail_ready:
                raise ValueError("邮箱暂不可用，请检查设置中的邮件开关、收件地址和 SMTP 配置")
            if goal.status not in {"DRAFT", "PAUSED", "ACTIVE", "RUNNING"}:
                raise ValueError("当前任务无法开启推送")
            current.update(enabled=True, pending=False, stage="active", channel=channel)
            cfg.update(schedule_anchor=datetime.now(timezone.utc).isoformat(), schedule_anchor_reason="subscribe")
            if goal.status in {"DRAFT", "PAUSED"}:
                goal.status = "ACTIVE"
    else:
        current.update(enabled=False, pending=False, stage="off")
        current.pop("channel", None)
    goal.life_config = {**cfg, "delivery": current}
    sync_schedule_flags(goal, current.get("enabled") is True)


def result_kind(goal):
    # 邮箱专投仍需保留去重记录，不能计入项目收件箱、未读或每日摘要。
    return "email_only" if (goal.life_config or {}).get("delivery", {}).get("channel") == "email" else goal.kind
