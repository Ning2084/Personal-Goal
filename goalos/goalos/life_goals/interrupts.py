"""按用户原文决定还要确认什么。已经写明的不再问，一次列出全部缺口。"""

from __future__ import annotations

import logging
import re
from typing import Any

from goalos.life_goals.clarify import absorb_stated, apply_confirmed, stated_language
from goalos.schemas.enums import GoalStatus

log = logging.getLogger("goalos.interrupts")


FIELDS = {
    "learn_tech": "week_count language level hours outcome constraints resources",
    "news_brief": "topics region content_language cadence sources exclude_keywords",
    "media_reco": "media_types genres cadence avoid_genres platform region reco_count",
    "novel_reco": "genres length_pref cadence avoid_genres author reco_count",
    "trip_plan": "origin destination depart_at return_at party_size budget_cny interests pace transport_prefs",
    "dining_reco": "location meal_slot party_size cuisine_prefs avoid_cuisines budget_cny",
}


def intake_prompt(kind, known):
    from datetime import datetime
    from goalos.life_goals.learn_pipeline import SH_TZ

    return f"""
你是个人任务助手。自主判断是否需要人类确认，必须且仅调用一次 request_user_input 或 prepare_task，不返回正文。\n信息充分、用户明确指定全部条件或要求直接执行时，用 prepare_task。仅在需要用户判断时用 request_user_input。任务 {kind}，今天是 {datetime.now(SH_TZ):%Y-%m-%d}。
允许的字段 {FIELDS.get(kind, '')}。已知偏好 {known or {}}。facts 只提取原文明示的字段值，不推测。示例和推荐方案不能作为已知事实，不确定的字段省略。
周期 week_count 用2至24的整数周，cadence 用每天、每周、每两周、每月、每季度等。出行时间精确到 YYYY-MM-DD HH:00。
一次列齐会实质影响结果的缺口。每项用具体中文问一个问题，给出2到4个不同的可用值，首项为建议并简述依据，不包含其他、无偏好、发送渠道。已有事实不要问。
长期目标先问周期，再按需问当前基础、投入时间、期望成果等，最多4项。只在开发任务时问编程语言。
新闻考虑主题、地区、语言和周期。影视与小说在用户明示数量时填写数字 reco_count（如三部填3），不主动追问数量。考虑题材、类型或篇幅和周期，周末观影并不代表按周推送。旅行要有起终点、日期、人数和预算。用餐要有具体位置、人数和餐次。
items 示例 [{{"key":"week_count","question":"计划用几周完成？","options":[{{"title":"8周","value":"8周","detail":"每两周验收一个阶段","recommended":true}},{{"title":"12周","value":"12周"}}]}}]。
"""


def _software(text: str) -> bool:
    return bool(re.search(r"agent|开发|编程|代码|程序|软件", text or "", re.I))


def _choice(question: str, key: str, labels: list[str]) -> dict[str, Any]:
    return {
        "key": key,
        "question": question,
        "options": [{"title": label, "detail": "", "value": label, "recommended": False} for label in labels],
    }


def _named(text: str, words: tuple[str, ...]) -> bool:
    return any(word in (text or "") for word in words)


def _open(text: str, prefs: dict[str, Any], key: str, words: tuple[str, ...] = ()) -> bool:
    if str(prefs.get(key) or "").strip():
        return False
    if key == "content_language" and str(prefs.get("language") or "").strip() in {"中文", "英文", "中英对照"}:
        return False
    return not _named(text, words)


def kind_parameter_interrupts(kind: str, description: str, prefs: dict[str, Any] | None) -> list[dict[str, Any]]:
    """五类任务的参数必须点选确认。原文里已经写明的不再问，也不套默认值。"""
    text = description or ""
    stored = dict(prefs or {})
    items: list[dict[str, Any]] = []

    def add(key: str, question: str, labels: list[str], words: tuple[str, ...]) -> None:
        if _open(text, stored, key, words):
            items.append(_choice(question, key, labels))

    if kind == "news_brief":
        add("topics", "请选择关注主题", ["粮食安全", "房价", "AI/具身智能", "股市"], ("粮食", "房价", "股市", "具身"))
        add("region", "请确认地域", ["中国", "美国", "国际"], ("中国", "美国", "国际"))
        add("content_language", "请确认内容语言", ["中文", "英文", "中英对照"], ("中文", "英文", "中英"))
        add("cadence", "请确认推送周期", ["每周", "每天", "每两周", "每月"], ("每天", "每周", "每两周", "每月", "每季度"))
    elif kind == "media_reco":
        add("media_types", "请确认影视类型", ["电影", "电视剧", "纪录片"], ("电影", "电视剧", "纪录片"))
        add("genres", "请确认偏好题材", ["悬疑", "科幻", "剧情", "喜剧"], ("悬疑", "科幻", "剧情", "喜剧", "爱情", "推理"))
        add("cadence", "请确认推送周期", ["每月", "每两月", "每季度"], ("每月", "每两月", "每季度", "每周"))
    elif kind == "novel_reco":
        add("genres", "请确认偏好题材", ["科幻", "推理", "剧情", "历史"], ("科幻", "推理", "剧情", "历史", "悬疑"))
        add("length_pref", "请确认篇幅", ["短篇", "中长篇", "长篇"], ("短篇", "中长篇", "长篇"))
        add("cadence", "请确认推送周期", ["每月", "每季度", "每半年"], ("每月", "每季度", "每半年"))
    elif kind == "trip_plan":
        add("origin", "请填写出发城市", ["北京", "上海", "广州"], ("出发",))
        add("destination", "请填写抵达城市", ["大连", "成都", "西安"], ("抵达", "目的地"))
        if not re.search(r"\d+\s*[人位]", text) and not stored.get("party_size"):
            add("party_size", "请填写人数", ["1人", "2人", "4人"], ())
        if not re.search(r"\d+\s*(?:元|块)", text) and not stored.get("budget_cny"):
            add("budget_cny", "请填写总预算", ["3000元", "8000元", "15000元"], ("预算",))
    elif kind == "dining_reco":
        add("location", "请填写当前地点或定位", ["北京三里屯", "上海静安寺", "广州天河城"], ("附近", "商圈"))
        if not re.search(r"\d+\s*[人位]", text) and not stored.get("party_size"):
            add("party_size", "请填写人数", ["1人", "2人", "4人"], ())
        add("meal_slot", "请确认餐次", ["午饭", "晚饭"], ("午饭", "晚饭", "午餐", "晚餐", "中饭"))
    return items


def fallback_interrupts(description: str, prefs: dict[str, Any] | None, kind: str | None = None) -> list[dict[str, Any]]:
    """模型不可用时的缺口。原文里的 8 周不算缺口。已写明的参数不再问。"""
    if kind and kind != "learn_tech":
        return kind_parameter_interrupts(kind, description, prefs)
    stored = absorb_stated(description, prefs)
    text = description or ""
    items: list[dict[str, Any]] = []
    if not stored.get("week_count"):
        items.append(
            {
                "key": "week_count",
                "question": "请确认周期",
                "options": [
                    {"title": "8周", "detail": "分四个阶段，每两周验收一次", "value": "8周", "recommended": True},
                    {"title": "12周", "detail": "想排得更从容可以用 12 周", "value": "12周", "recommended": False},
                ],
            }
        )
    blob = f"{text} {stored.get('goal_text') or ''}"
    if _software(blob) and not stored.get("language") and not stated_language(text):
        items.append(
            {
                "key": "language",
                "question": "请确认主要语言",
                "options": [
                    {"title": "Python", "detail": "做 agent 时常用", "value": "Python", "recommended": True},
                    {"title": "Java", "detail": "按 Java 来排", "value": "Java", "recommended": False},
                ],
            }
        )
    return items


def normalize(key, value, prefs):
    from goalos.services.cadence import CADENCE_ZH, cadence_interval

    raw = str(value).strip()
    if not raw or raw in {"其他", "其它", "无偏好", "None"}:
        raise ValueError("请填写具体值")
    if key == "reco_count":
        if not raw.isdecimal() or not 1 <= int(raw) <= 20:
            raise ValueError("推荐数量请填写 1 到 20 的整数")
        return str(int(raw))
    if key == "week_count":
        match = re.fullmatch(r"(\d+)\s*(?:个)?(周|星期|个月|月|天)?", raw)
        if not match:
            raise ValueError("请输入周期，例如 6 周或 3 个月")
        n = int(match[1])
        n = n * 4 if match[2] in {"月", "个月"} else (n + 6) // 7 if match[2] == "天" else n
        if not 2 <= n <= 24:
            raise ValueError("当前清单支持 2 至 24 周")
        return f"{n}周"
    if key in {"party_size", "budget_cny"}:
        match = re.fullmatch(r"(\d+)\s*(人|位|元|块|万|万元)?", raw.replace(",", ""))
        if not match or int(match[1]) < 1 or (
            key == "party_size" and match[2] not in (None, "人", "位")
        ) or (key == "budget_cny" and match[2] in ("人", "位")):
            raise ValueError("请填写正整数")
        return str(int(match[1]) * (10000 if "万" in raw else 1))
    if key == "cadence":
        raw = {v: k for k, v in CADENCE_ZH.items()}.get(raw, raw)
        if not cadence_interval(raw):
            raise ValueError("请输入周期，例如每天、每3天或每2周")
    if key in {"depart_at", "return_at"}:
        from goalos.services.occasion import parse_hour_stamp
        stamp = parse_hour_stamp(raw)
        if not stamp or stamp.minute or stamp.second:
            raise ValueError("请填写整点，格式为 YYYY-MM-DD HH:00")
        start = parse_hour_stamp(prefs.get("depart_at"))
        if key == "return_at" and start and stamp <= start:
            raise ValueError("返程时间须晚于出发时间")
        raw = stamp.strftime("%Y-%m-%d %H:00")
    return raw


def prepare_items(kind, text, prefs, data):
    allowed = FIELDS[kind].split()
    facts = dict(data.get("facts") or {})
    for key in allowed:
        val = facts.get(key)
        if not val or prefs.get(key):
            continue
        try:
            raw = normalize(key, "、".join(map(str, val)) if isinstance(val, list) else val, prefs)
            prefs, _ = apply_confirmed(prefs, "", key, raw, key=key)
        except ValueError:
            continue

    rows = {}
    for item in data.get("items") or []:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key", ""))
        ask = str(item.get("question") or "").strip()[:100]
        if key not in allowed or prefs.get(key) or not ask or not isinstance(item.get("options"), list):
            continue
        if key == "content_language" and prefs.get("language"):
            continue
        options = {}
        for opt in item["options"]:
            if not isinstance(opt, dict) or opt.get("title") in ("其他", "其它", "无偏好"):
                continue
            try:
                raw = normalize(key, opt.get("value") or opt.get("title"), prefs)
            except ValueError:
                continue
            options.setdefault(raw, dict(value=raw, title=str(opt.get("title") or raw)[:30],
                                         detail=str(opt.get("detail") or "")[:90], recommended=bool(opt.get("recommended"))))
        if len(options) >= 2:
            rows[key] = dict(key=key, question=ask, options=list(options.values())[:4])
    result = []
    for key in rows:
        row = rows[key]
        opts = sorted(row["options"], key=lambda o: not o["recommended"])
        if key == "week_count":
            for opt in opts:
                opt["title"] = opt["value"]
        row["options"] = [dict(o, recommended=i == 0) for i, o in enumerate(opts)]
        result.append(row)
    result.sort(key=lambda q: q["key"] != "week_count")
    return prefs, result


async def ensure_learn_interrupts(goal: Any, client: Any | None, *, parsed=None) -> bool:
    kind = goal.kind
    cfg = dict(goal.life_config or {})
    if kind not in FIELDS or cfg.get("is_project") or cfg.get("interrupts_ready"):
        return False
    from goalos.life_goals.harness import decide, dispatch

    if parsed is None:
        if client is None:
            raise RuntimeError("任务解析服务不可用")
        parsed = await decide(client, kind, goal.description or "", cfg.get("preferences"))
    if kind == "learn_tech":
        parsed.preferences = {**(cfg.get("preferences") or {}), **parsed.preferences}
    dispatch(goal, parsed)
    return True


def apply_interrupt_answers(goal: Any, pairs: list[tuple[str, str]]) -> None:
    cfg = dict(goal.life_config or {})
    queue = list(cfg.get("interrupts") or [])
    if len(pairs) != 1 or not queue or pairs[0][0] != queue[0]["question"]:
        raise ValueError("问题已更新，请按顺序确认当前一项")
    current = queue.pop(0)
    key = current["key"]
    prefs = dict(cfg.get("preferences") or {})
    raw = normalize(key, pairs[0][1], prefs)
    prefs, _ = apply_confirmed(prefs, "", current["question"], raw, key=key)
    if key == "depart_at":
        from datetime import timedelta
        from goalos.services.occasion import parse_hour_stamp
        start = parse_hour_stamp(raw)
        for item in queue:
            if item["key"] == "return_at":
                item["options"] = _choice("", "", [(start + timedelta(days=d)).strftime("%Y-%m-%d %H:00") for d in (3, 5)])["options"]
                item["options"][0]["recommended"] = True
        if prefs.get("return_at") and parse_hour_stamp(prefs["return_at"]) <= start:
            raise ValueError("出发时间须早于返程时间")
    if key == "week_count":
        from goalos.life_goals.learn_pipeline import long_goal_title
        goal.title = long_goal_title(prefs, fallback=goal.title)
    if prefs.get("cadence"):
        cfg["cadence"] = prefs["cadence"]
    if cfg.get("intake_call"):
        call = cfg["intake_call"]
        cfg["intake_call"] = {**call, "state": "waiting" if queue else "completed",
                              "answered": [*call.get("answered", []), key]}
    cfg.update(preferences=prefs, interrupts=queue)
    goal.life_config = cfg
    goal.clarifying_questions = [item["question"] for item in queue]
    goal.status = GoalStatus.WAITING_USER.value if queue else cfg.get("resume_status", GoalStatus.DRAFT.value)
