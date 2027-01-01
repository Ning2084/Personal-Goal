"""旅游 / 饭店的一次性方案，以及旅游的天气与预约提醒。"""

from __future__ import annotations

import html
import logging
import re
import time
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from goalos.life_goals.delivery import result_kind
from goalos.db.models import GoalRow, LifeResultRow
from goalos.services.life_results import inbox_summary_line
from goalos.llm.deepseek import get_deepseek_client, require_deepseek_configured

log = logging.getLogger("goalos.occasion")

SH_TZ = ZoneInfo("Asia/Shanghai")
OCCASION_KINDS = frozenset({"trip_plan", "dining_reco"})

_WMO = {
    0: "晴",
    1: "大部晴朗",
    2: "多云",
    3: "阴",
    45: "雾",
    48: "冻雾",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "冻雨",
    67: "冻雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "雪粒",
    80: "小阵雨",
    81: "阵雨",
    82: "大阵雨",
    85: "小阵雪",
    86: "阵雪",
    95: "雷暴",
    96: "雷暴",
    99: "雷暴",
}
_WEEKDAY = "一二三四五六日"
_RAINY = {51, 53, 55, 61, 63, 65, 66, 67, 80, 81, 82}
_SNOWY = {71, 73, 75, 77, 85, 86}
_SEVERE = {65, 67, 75, 82, 86, 95, 96, 99}


def parse_hour_stamp(raw: Any) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text[:19], fmt).replace(tzinfo=SH_TZ)
        except ValueError:
            continue
    return None


def should_remind_on(depart: datetime, ret: datetime, now: datetime) -> bool:
    """
    长行程：出发前 7 天内每天一条，出发当天之后保持静默。
    短于 7 天的行程：按实际天数，从出发前相应天数到返程当天每天一条。
    """
    today = now.astimezone(SH_TZ).date()
    depart_d = depart.astimezone(SH_TZ).date()
    return_d = ret.astimezone(SH_TZ).date()
    if return_d < depart_d:
        return_d = depart_d
    trip_len = (return_d - depart_d).days + 1
    if trip_len < 7:
        start = depart_d - timedelta(days=trip_len - 1)
        end = return_d
    else:
        start = depart_d - timedelta(days=6)
        end = depart_d
    return start <= today <= end


def reminders_enabled(goal: GoalRow) -> bool:
    prefs = (goal.life_config or {}).get("preferences") or {}
    if not isinstance(prefs, dict):
        return False
    raw = str(prefs.get("follow_reminders") or "").strip().lower()
    return raw in {"开启", "1", "true", "on", "yes"}


def _prefs(goal: GoalRow) -> dict[str, Any]:
    prefs = (goal.life_config or {}).get("preferences") or {}
    return prefs if isinstance(prefs, dict) else {}


def _reservations(data: dict[str, Any]) -> list[dict[str, str]]:
    raw = data.get("reservations") if isinstance(data.get("reservations"), list) else []
    out: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        out.append(
            {
                "name": str(item.get("name") or "").strip()[:80],
                "release_hint": str(item.get("release_hint") or "").strip()[:160],
            }
        )
    return out[:12]


async def save_occasion_plan(session: AsyncSession, goal: GoalRow, *, commit: bool = True, client: Any = None) -> None:
    """覆盖写入任务上的一份方案，不投递收件箱。"""
    require_deepseek_configured()
    from goalos.life_goals.reco_pipeline import _format_body

    client = client or get_deepseek_client()
    prefs = _prefs(goal)
    kind = goal.kind or ""
    if kind == "trip_plan":
        extra = (
            "这是一份完整旅游行程，不是周期报道。\n"
            "sections 至少包括：交通对比、按天安排、住宿。\n"
            "另给 reservations 数组：行程里需要预约或抢票的景点，只写名称。"
            '每项 {"name":"景点名"}。'
            "正文里写给游客看的买票说明：点明微信公众号、微信小程序或手机 App 的名称，有多个就并列；"
            "按人数列出分项预算、每日通勤时间和雨天备选。缺少可靠信息时不要猜测放票时间、优惠和余票。"
            "没有这类景点则 reservations 为空数组。"
        )
    else:
        extra = (
            "这是一次性饭店推荐，不是周期报道，无需讨论推送。\n"
            "sections 固定两轨：性价比、味道优先。味道优先人均不超过性价比的 3 倍。\n"
            "reservations 给空数组。"
        )
    system = (
        "只输出一个 JSON 对象，不要 Markdown 围栏。简体中文。\n"
        "直接给方案，不列偏好确认清单，不提问或讨论推送。不要编造门店、开放时间和折扣。价格注明参考区间，未核实的细节提示用户出发前复核。\n"
        f"{extra}\n"
        '{"summary":"一句话","reservations":[],"sections":[{"title":"","detail":"","items":[{"name":"","why":"","note":""}]}]}'
    )
    user = (
        f"标题：{goal.title}\n"
        f"描述：{(goal.description or '')[:1200]}\n"
        f"偏好：{prefs}\n"
    )
    data = await client.complete_json(system, user, temperature=0.4, max_tokens=4096)
    data = data if isinstance(data, dict) else {}
    summary, body = _format_body(data)
    cfg = dict(goal.life_config or {})
    from goalos.services.task_document import sync_document

    sync_document(cfg, goal.title, body)
    cfg["plan"] = {
        "summary": summary,
        "body": body,
        "unread": True,
        "generated_at": datetime.now(SH_TZ).isoformat(),
        "reservations": _reservations(data) if kind == "trip_plan" else [],
    }
    goal.life_config = cfg
    flag_modified(goal, "life_config")
    if commit:
        await session.commit()


def weather_phrase(code: int | None) -> str:
    if code is None:
        return "天气变化"
    return _WMO.get(int(code), "天气变化")


def _temp_pair(lo: float | None, hi: float | None) -> str:
    if lo is None or hi is None:
        return ""
    a, b = int(round(min(lo, hi))), int(round(max(lo, hi)))
    return f"{a}°～{b}°"


def clothing_advice(*, feel_lo: float, feel_hi: float, code: int | None, rain: float | None) -> str:
    mid = (feel_lo + feel_hi) / 2
    if mid >= 28:
        wear = "短袖即可，注意防晒和补水"
    elif mid >= 23:
        wear = "短袖或薄长袖，中午防晒"
    elif mid >= 18:
        wear = "长袖衬衫，可以带一件薄外套"
    elif mid >= 12:
        wear = "毛衣或薄夹克"
    elif mid >= 6:
        wear = "外套加毛衣"
    elif mid >= 0:
        wear = "厚外套或薄羽绒服，围巾帽子备上"
    else:
        wear = "羽绒服、帽子和手套"
    gap = feel_hi - feel_lo
    if gap >= 8:
        wear += "，早晚再加一件"
    wet = (code in _RAINY or code in _SNOWY) or (rain is not None and rain >= 40)
    if code in _SNOWY:
        wear += "，鞋底选防滑的"
    elif wet:
        wear += "，带一把伞"
    return wear


def outdoor_advice(*, code: int | None, rain: float | None, wind: float | None, feel_lo: float, feel_hi: float) -> str:
    if code in _SEVERE or feel_hi >= 35 or feel_lo <= -10:
        return "不适合长时间室外活动，优先安排室内场馆。"
    if wind is not None and wind >= 40:
        return "风比较大，不适合海边和露台久留，室外活动缩短时间。"
    if code in {63, 65, 66, 67, 81, 82} or (rain is not None and rain >= 70):
        return "可以短时室外走动，地面湿滑，长时间游览改到室内更合适。"
    if code in {51, 53, 55, 61, 80} or (rain is not None and rain >= 40):
        return "适合室外活动，带伞，路滑就走慢一点。"
    if code in _SNOWY:
        return "可以室外活动，路滑，控制在体力允许的范围。"
    if code in {45, 48}:
        return "可以室外活动，能见度一般，开车放慢速度。"
    return "适合室外活动。"


def describe_weather_day(
    *,
    day: str,
    today: date,
    code: int | None,
    hi: float | None,
    lo: float | None,
    feel_hi: float | None,
    feel_lo: float | None,
    rain: float | None,
    wind: float | None = None,
) -> str:
    current = date.fromisoformat(day)
    label = f"{current.month}月{current.day}日 周{_WEEKDAY[current.weekday()]}"
    if current == today:
        label += "（今天）"
    sky = weather_phrase(code)
    facts = [f"{label} {sky}"]
    if lo is not None and hi is not None:
        gap = int(round(abs(hi - lo)))
        facts.append(f"气温 {_temp_pair(lo, hi)}，日夜温差 {gap}°")
    flo = feel_lo if feel_lo is not None else lo
    fhi = feel_hi if feel_hi is not None else hi
    if flo is not None and fhi is not None:
        facts.append(f"体感 {_temp_pair(flo, fhi)}")
    if rain is not None:
        facts.append(f"降水概率 {int(round(rain))}%")
    second = ""
    if flo is not None and fhi is not None:
        second = (
            f"衣着：{clothing_advice(feel_lo=flo, feel_hi=fhi, code=code, rain=rain)}。"
            f"室外：{outdoor_advice(code=code, rain=rain, wind=wind, feel_lo=flo, feel_hi=fhi)}"
        )
    return "\n".join(part for part in ("，".join(facts), second) if part)


def reminder_needs_refresh(body: str | None) -> bool:
    text = body or ""
    if any(
        word in text
        for word in ("参考规则", "规则", "尚无", "不清楚", "出发前一天下午", "多数凭证件", "在上面的入口", "没有每天放票")
    ):
        return True
    if re.search(r"(?m)^体感 ", text):
        return True
    weather_ok = all(word in text for word in ("体感", "日夜温差", "衣着", "室外"))
    return not weather_ok


def _scrub(text: str) -> str:
    cleaned = text or ""
    cleaned = re.sub(r"参考规则[:：]?", "", cleaned)
    for word in ("规则", "尚无", "不清楚", "不确定"):
        cleaned = cleaned.replace(word, "")
    return re.sub(r"\s{2,}", " ", cleaned).strip(" ，。;；")


_CLOCK = re.compile(r"(?:每[天日])?(?:上午|下午|晚上|中午)?\s*\d{1,2}\s*(?:[:：]\s*\d{2}|点)")


def clock_release(text: str) -> str:
    """只保留带具体钟点的放票说明。开放时段和没有钟点的句子丢掉。"""
    cleaned = _scrub(text)
    if not cleaned or not _CLOCK.search(cleaned):
        return ""
    if any(word in cleaned for word in ("页面", "入口", "没有每天", "不用预约")):
        return ""
    if re.search(r"\d{1,2}\s*[:：]\s*\d{2}\s*[-~～至到]\s*\d{1,2}", cleaned) and not re.search(
        r"放票|开售|可订|放出", cleaned
    ):
        return ""
    return cleaned


def closures_this_week(today: date, closed: str) -> str:
    text = closed or ""
    found = [i for i, name in enumerate("一二三四五六日") if f"周{name}" in text or f"星期{name}" in text]
    if not found:
        return ""
    skip_holiday = "节假日" in text
    hits: list[str] = []
    for offset in range(7):
        current = today + timedelta(days=offset)
        if current.weekday() not in found:
            continue
        if skip_holiday and (current.month, current.day) == (1, 1):
            continue
        hits.append(f"{current.month}月{current.day}日周{_WEEKDAY[current.weekday()]}")
    if not hits:
        return ""
    return "、".join(hits) + "不开放"


def _venue_free(info: dict[str, str]) -> bool:
    blob = " ".join(str(info.get(key) or "") for key in ("channels", "free", "concessions"))
    return bool(re.search(r"门票免费|免费开放|免费参观|免费入馆|免预约入馆", blob))


def format_spot(index: int, name: str, info: dict[str, str], *, today: date | None = None) -> str:
    channels = _scrub(info.get("channels") or "")
    if not channels:
        channels = f"微信搜索「{name}」的公众号或小程序。"
    release = clock_release(info.get("release") or "")
    concessions = "" if _venue_free(info) else _scrub(info.get("concessions") or "")
    closed = closures_this_week(today or datetime.now(SH_TZ).date(), info.get("closed") or "")
    bits = [f"在哪买：{channels.strip('。')}"]
    if release:
        bits.append(f"放票时间：{release.strip('。')}")
    if concessions:
        bits.append(f"优惠：{concessions.strip('。')}")
    if closed:
        bits.append(closed.strip("。"))
    return f"{index}. {name}\n" + "。".join(bits) + "。"


def _num(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _at(daily: dict[str, Any], key: str, index: int) -> Any:
    values = daily.get(key) or []
    return values[index] if index < len(values) else None


async def _forecast(city: str, *, today: date | None = None) -> str:
    name = (city or "").strip()
    if not name:
        return ""
    anchor = today or datetime.now(SH_TZ).date()
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            geo = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": name, "count": 1, "language": "zh"},
            )
            geo.raise_for_status()
            hits = (geo.json() or {}).get("results") or []
            if not hits:
                return ""
            lat = hits[0]["latitude"]
            lng = hits[0]["longitude"]
            cast = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lng,
                    "daily": ",".join(
                        [
                            "weather_code",
                            "temperature_2m_max",
                            "temperature_2m_min",
                            "apparent_temperature_max",
                            "apparent_temperature_min",
                            "precipitation_probability_max",
                            "wind_speed_10m_max",
                        ]
                    ),
                    "forecast_days": 7,
                    "timezone": "Asia/Shanghai",
                },
            )
            cast.raise_for_status()
            daily = (cast.json() or {}).get("daily") or {}
    except Exception as exc:  # noqa: BLE001
        log.warning("forecast failed city=%s err=%s", name, exc)
        return ""
    blocks: list[str] = []
    for i, day in enumerate(daily.get("time") or []):
        code = _at(daily, "weather_code", i)
        blocks.append(
            describe_weather_day(
                day=str(day),
                today=anchor,
                code=int(code) if code is not None else None,
                hi=_num(_at(daily, "temperature_2m_max", i)),
                lo=_num(_at(daily, "temperature_2m_min", i)),
                feel_hi=_num(_at(daily, "apparent_temperature_max", i)),
                feel_lo=_num(_at(daily, "apparent_temperature_min", i)),
                rain=_num(_at(daily, "precipitation_probability_max", i)),
                wind=_num(_at(daily, "wind_speed_10m_max", i)),
            )
        )
    return "\n\n".join(blocks)


_SNIPPET = re.compile(r'class="result__snippet"[^>]*>(.*?)</a>', re.S)
_TITLE = re.compile(r'class="result__a"[^>]*>(.*?)</a>', re.S)


def _plain(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", "", fragment or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


async def _fetch_snippets(query: str) -> list[str]:
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
            resp = await client.post(
                "https://html.duckduckgo.com/html/",
                data={"q": query},
                headers={"User-Agent": "Mozilla/5.0"},
            )
            resp.raise_for_status()
            page = resp.text
    except Exception as exc:  # noqa: BLE001
        log.warning("ticket search failed q=%s err=%s", query, exc)
        return []
    if "anomaly-modal" in page or "result__snippet" not in page:
        return []
    titles = [_plain(x) for x in _TITLE.findall(page)]
    snippets = [_plain(x) for x in _SNIPPET.findall(page)]
    lines: list[str] = []
    for i, snippet in enumerate(snippets[:5]):
        if not snippet:
            continue
        title = titles[i] if i < len(titles) else ""
        lines.append(f"{title} {snippet}"[:320])
    return lines


_SPAM = ("百度文库", "百度知道", "欣欣旅游", "cncn.com", "团购票")


def _keep_snippet(line: str, name: str) -> bool:
    if not line or any(mark in line for mark in _SPAM):
        return False
    token = name.replace("大连", "").strip() or name
    return token in line or name in line


async def _web_snippets(city: str, name: str) -> str:
    queries = (
        f"{name} 官方微信 公众号 小程序",
        f"{city}{name} 几点放票",
        f"{name} 取消预约 身份证",
        f"{name} 儿童 学生 老人 军人 免票",
    )
    seen: list[str] = []
    picked: list[str] = []
    for query in queries:
        bucket: list[str] = []
        for line in await _fetch_snippets(query):
            if not _keep_snippet(line, name) or line in seen:
                continue
            seen.append(line)
            bucket.append(line)
            if len(bucket) >= 3:
                break
        picked.extend(bucket)
    if picked:
        return "\n".join(f"{i}. {line}" for i, line in enumerate(picked, 1))
    time.sleep(1.2)
    picked = []
    seen = []
    for query in queries[:2]:
        for line in await _fetch_snippets(query):
            if not _keep_snippet(line, name) or line in seen:
                continue
            seen.append(line)
            picked.append(line)
            if len(picked) >= 4:
                break
    return "\n".join(f"{i}. {line}" for i, line in enumerate(picked, 1))


def _fallback_ticket(name: str) -> dict[str, str]:
    return {
        "channels": f"微信搜索「{name}」的公众号或小程序。",
        "release": "",
        "concessions": "",
        "closed": "",
    }


async def _lookup_ticket(city: str, name: str) -> dict[str, str]:
    query_city = city or ""
    evidence = await _web_snippets(query_city, name)
    if not evidence:
        return _fallback_ticket(name)
    system = (
        "你根据检索摘录给游客写购票说明，只采用摘录里写明的事实。简体中文。\n"
        "不要写「规则」「参考」「尚无」「不清楚」「以公告为准」。\n"
        "同一件事有冲突时，采用年份更近的说法。\n"
        "限时活动、专场免费票的钟点不要写成平时每天的放票时间。\n"
        "忽略索道、游船、演出单独票。\n"
        "channels：写清微信公众号、微信小程序或手机 App 的名称，多个用顿号隔开。\n"
        "release：只写每天放票的具体钟点，例如每天下午17:00、每天上午9:00。没有钟点就留空，不要写提前几天，不要写开放时段。\n"
        "concessions：门票收费时，只写儿童、学生、老人、现役军人、退役军人里摘录写到的优惠。门票免费则留空。\n"
        "closed：每周几不开放，例如每周一。没有则空字符串。\n"
        '{"channels":"","release":"","concessions":"","closed":""}'
    )
    try:
        require_deepseek_configured()
        data = await get_deepseek_client().complete_json(
            system,
            f"景点：{city}{name}\n摘录：\n{evidence}",
            temperature=0.1,
            max_tokens=700,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("ticket brief failed name=%s err=%s", name, exc)
        return _fallback_ticket(name)
    if not isinstance(data, dict):
        return _fallback_ticket(name)
    info = {key: str(data.get(key) or "").strip() for key in ("channels", "release", "concessions", "closed")}
    cancelled = re.search(r"取消个人预约|取消预约制|免预约入馆|不需要提前预约", evidence)
    reinstated = re.search(r"20(2[5-9]|[3-9]\d).{0,80}(实行|恢复).{0,12}预约", evidence)
    if cancelled and not reinstated:
        info["channels"] = f"门票免费，带身份证到馆即可。微信公众号「{name}」。"
        info["release"] = ""
        info["concessions"] = ""
    else:
        info["release"] = clock_release(info.get("release") or "") or _release_from_evidence(evidence)
    if not info["channels"]:
        return _fallback_ticket(name)
    return info


def _release_from_evidence(evidence: str) -> str:
    for sent in re.split(r"[。\n]", evidence or ""):
        if not re.search(r"放票|开售|可订|放出|开始预约", sent):
            continue
        if re.search(r"\d{1,2}\s*[:：]\s*\d{2}\s*[-~～至到]\s*\d{1,2}", sent):
            continue
        matched = _CLOCK.search(sent)
        if not matched:
            continue
        clock = re.sub(r"\s+", "", matched.group(0))
        prefix = "每天" if re.search(r"每[天日]", sent) else ""
        if prefix and clock.startswith("每天"):
            prefix = ""
        return f"{prefix}{clock}放票"
    return ""


async def _spot_section(city: str, reservations: list[dict[str, Any]], *, today: date | None = None) -> str:
    names = []
    for item in reservations:
        if isinstance(item, dict) and item.get("name"):
            names.append(str(item["name"]).strip())
    names = names[:8]
    if not names:
        return "这份行程里没有需要预约或抢票的景点。"
    blocks: list[str] = []
    for i, name in enumerate(names, 1):
        info = await _lookup_ticket(city, name)
        blocks.append(format_spot(i, name, info, today=today))
    return "\n\n".join(blocks)


def _reminder_body(*, weather: str, spots: str, city: str) -> str:
    place = city or "目的地"
    lines = [
        f"一、{place}从今天起一周的天气",
        "",
        weather or "这次没有取到天气预报。",
        "",
        "二、需要预约或抢票的景点",
        "",
        spots,
    ]
    return "\n".join(lines).strip()


def _build_locked(cfg: dict[str, Any], today_key: str) -> bool:
    raw = str(cfg.get("reminder_build_on") or "")
    if not raw.startswith(today_key + "|"):
        return False
    try:
        started = float(raw.split("|", 1)[1])
    except ValueError:
        return False
    return time.time() - started < 180


async def tick_trip_reminders(session: AsyncSession) -> int:
    """打开出行提醒的执行中旅游任务：窗口内每天往收件箱发一条。"""
    goals = (
        await session.execute(
            select(GoalRow).where(GoalRow.kind == "trip_plan", GoalRow.status.in_(("ACTIVE", "PAUSED")))
        )
    ).scalars().all()
    now = datetime.now(SH_TZ)
    today_key = now.date().isoformat()
    sent = 0
    for goal in goals:
        from goalos.life_goals.delivery import delivery_enabled
        if not delivery_enabled(goal) or not reminders_enabled(goal) or goal.status != "ACTIVE":
            continue
        prefs = _prefs(goal)
        depart = parse_hour_stamp(prefs.get("depart_at"))
        ret = parse_hour_stamp(prefs.get("return_at"))
        if not depart or not ret or not should_remind_on(depart, ret, now):
            continue
        cfg = dict(goal.life_config or {})
        plan = cfg.get("plan") if isinstance(cfg.get("plan"), dict) else {}
        if not (plan.get("body") or ""):
            continue
        title = f"出行提醒_{now.year}.{now.month}.{now.day}"
        existing = (
            await session.execute(
                select(LifeResultRow).where(LifeResultRow.goal_id == goal.id, LifeResultRow.title == title)
            )
        ).scalar_one_or_none()
        stale = existing is not None and reminder_needs_refresh(existing.body)
        if goal.status != "ACTIVE" and not stale:
            continue
        if cfg.get("last_trip_reminder_on") == today_key and existing and not stale:
            continue
        if existing and not reminder_needs_refresh(existing.body):
            cfg["last_trip_reminder_on"] = today_key
            goal.life_config = cfg
            flag_modified(goal, "life_config")
            await session.commit()
            continue
        if _build_locked(cfg, today_key):
            continue
        cfg["reminder_build_on"] = f"{today_key}|{time.time()}"
        goal.life_config = cfg
        flag_modified(goal, "life_config")
        await session.commit()
        city = str(prefs.get("destination") or "")
        try:
            weather = await _forecast(city, today=now.date())
            reservations = plan.get("reservations") if isinstance(plan.get("reservations"), list) else []
            spots = await _spot_section(city, reservations, today=now.date())
            body = _reminder_body(weather=weather, spots=spots, city=city)
        except Exception:
            log.exception("trip reminder build failed goal=%s", goal.id)
            fresh = dict(goal.life_config or {})
            fresh.pop("reminder_build_on", None)
            goal.life_config = fresh
            flag_modified(goal, "life_config")
            await session.commit()
            continue
        summary = inbox_summary_line(f"{city or '行程'}天气与预约提醒")
        if existing:
            existing.body = body
            existing.summary = summary
            existing.read_at = None
        else:
            session.add(
                LifeResultRow(
                    user_id=goal.user_id,
                    goal_id=goal.id,
                    kind=result_kind(goal),
                    title=title,
                    summary=summary,
                    body=body,
                )
            )
        cfg = dict(goal.life_config or {})
        cfg["last_trip_reminder_on"] = today_key
        cfg.pop("reminder_build_on", None)
        goal.life_config = cfg
        flag_modified(goal, "life_config")
        await session.commit()
        sent += 1
        log.info("trip reminder goal=%s title=%s", goal.id, title)
        await _email_goal(session, goal, title, body)
    return sent


async def _email_goal(session: AsyncSession, goal: GoalRow, subject: str, text: str) -> None:
    from goalos.services.mailer import deliver_mailbox

    await deliver_mailbox(session, user_id=goal.user_id, goal=goal, subject=subject, text=text)


async def tick_lunch_reminders(session: AsyncSession, *, now: datetime | None = None) -> int:
    """工作日午餐周期：当天一条收件箱提醒，并尝试发到邮箱。"""
    moment = (now or datetime.now(SH_TZ)).astimezone(SH_TZ)
    if moment.weekday() >= 5:
        return 0
    today_key = moment.date().isoformat()
    goals = (
        await session.execute(select(GoalRow).where(GoalRow.kind == "dining_reco", GoalRow.status == "ACTIVE"))
    ).scalars().all()
    sent = 0
    for goal in goals:
        from goalos.services.cadence import resolve_cadence

        from goalos.life_goals.delivery import delivery_enabled

        if resolve_cadence(goal) != "weekday_lunch" or not delivery_enabled(goal):
            continue
        meal = str(_prefs(goal).get("meal_slot") or "午餐")
        if moment.hour < (16 if "晚" in meal else 10):
            continue
        title = f"{meal}提醒_{moment.year}.{moment.month}.{moment.day}"
        existing = (
            await session.execute(
                select(LifeResultRow).where(LifeResultRow.goal_id == goal.id, LifeResultRow.title == title)
            )
        ).scalar_one_or_none()
        if existing:
            continue
        plan = (goal.life_config or {}).get("plan") or {}
        if not plan.get("body"):
            continue
        body = f"今天的{meal}建议\n\n{plan['body']}"
        session.add(
            LifeResultRow(
                user_id=goal.user_id,
                goal_id=goal.id,
                kind=result_kind(goal),
                title=title,
                summary=inbox_summary_line(body),
                body=body,
            )
        )
        cfg = dict(goal.life_config or {})
        cfg["last_lunch_reminder_on"] = today_key
        goal.life_config = cfg
        flag_modified(goal, "life_config")
        await session.commit()
        await _email_goal(session, goal, title, body)
        sent += 1
    return sent
