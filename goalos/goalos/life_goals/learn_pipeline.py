"""长期目标：按周排期。学技术、减肥等。每周人工验收，未完成则顺延后续周。"""

from __future__ import annotations

import html
import logging
import re
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse
from zoneinfo import ZoneInfo

import httpx

log = logging.getLogger("goalos.learn")

from goalos.db.models import GoalRow

SH_TZ = ZoneInfo("Asia/Shanghai")
LEVELS = ("了解", "熟悉", "精通")
THEMES = ("学技术", "减肥", "其他")
_LEVEL_ALIASES = {"能独立做": "熟悉", "能讲给别人": "精通"}


def resolve_level(raw: str | None) -> str:
    level = _LEVEL_ALIASES.get((raw or "").strip(), (raw or "").strip())
    return level if level in LEVELS else "了解"

_POINT_SYSTEM = """你是 GoalOS 的长期目标带教。根据目标类型、具体内容、周数和检索摘录，写出可以直接执行的任务清单。

学技术时按程度排：
- 了解：从安装、最小例子和官方文档里的基本操作排起。
- 熟悉：从能独立完成的缺口排起，写清命令、对象和完成标准。
- 精通：从设计、排错、边界和取舍排起。
减肥时按周写饮食、活动、称重和记录，给出可核对的做法，不要写成技术课。

只输出一个 JSON 对象，不要 Markdown：
{"weeks":[{"title":"本周题目","requirements":["具体要求1","具体要求2","具体要求3"],"acceptance":"怎样算完成","sources":["https://只从摘录里出现过的链接"]}]}

要求：
- weeks 条数与用户给出的周数完全一致，由浅到深，前后衔接。
- title 是这件事本身，不超过 22 个字，不要写成「第N周」或「学习某某」。
- 每周 3 到 5 条 requirements。每条是可以做完并核对的要求，写清对象、动作和结果，不超过 80 个字。
- 禁止空泛句子，例如「学习基础」「了解概念」「继续练习」「第N周学习某某」。
- acceptance 用一句话写本周验收标准。
- sources 只能填写检索摘录里出现过的 http 链接；摘录没有就给空数组。不要编造链接。
- 检索摘录里的主题、工具和步骤要写进对应周；摘录为空时按该主题的公开常识写具体要求。"""


def _prefs(goal: GoalRow) -> dict[str, Any]:
    prefs = (goal.life_config or {}).get("preferences") or {}
    return prefs if isinstance(prefs, dict) else {}


def week_count_of(prefs: dict[str, Any] | None, default: int = 8) -> int:
    raw = (prefs or {}).get("week_count")
    try:
        count = int(float(raw)) if raw not in (None, "") else default
    except (TypeError, ValueError):
        count = default
    return min(24, max(2, count))


def goal_theme(prefs: dict[str, Any] | None) -> str:
    theme = str((prefs or {}).get("goal_theme") or "学技术").strip()
    return theme if theme in THEMES else "学技术"


def subject_of(prefs: dict[str, Any] | None, fallback: str = "") -> str:
    return str((prefs or {}).get("tech_name") or fallback or "").strip()[:80]


def long_goal_title(prefs: dict[str, Any] | None, *, fallback: str = "") -> str:
    """工作台显示名：学技术写成「8周学习PostgreSQL」。"""
    theme = goal_theme(prefs)
    weeks = week_count_of(prefs)
    subject = subject_of(prefs, fallback)
    if theme == "减肥":
        return f"{weeks}周减肥" if not subject or subject == "减肥" else f"{weeks}周减肥：{subject}"
    if theme == "学技术":
        return f"{weeks}周学习{subject or '技术'}"
    return f"{weeks}周{subject or theme}"


def _points(text: str, tech: str, count: int) -> list[str]:
    parts = [p.strip() for p in re.split(r"[\n,，、;；]+", text or "") if p.strip()]
    points = parts[:count]
    while len(points) < count:
        points.append(f"{tech} 第{len(points) + 1}周")
    return points


_PLACEHOLDER_TITLE = re.compile(r"(第\s*\d+\s*周\s*$|第\s*\d+\s*周)")
_DDG_LINK = re.compile(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_DDG_SNIPPET = re.compile(r'class="result__snippet"[^>]*>(.*?)</(?:a|td)>', re.S)


def _plain(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", "", fragment or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _unwrap_ddg(href: str) -> str:
    raw = html.unescape(href or "").strip()
    if raw.startswith("//"):
        raw = "https:" + raw
    parsed = urlparse(raw)
    target = parse_qs(parsed.query).get("uddg", [""])[0]
    url = unquote(target) if target else raw
    if not url.startswith("http"):
        return ""
    return url.split("#", 1)[0][:300]


async def _search_snippets(query: str) -> list[dict[str, str]]:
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
        log.warning("learn search failed q=%s err=%s", query, exc)
        return []
    if "anomaly-modal" in page or "result__a" not in page:
        return []
    links = _DDG_LINK.findall(page)
    snippets = [_plain(item) for item in _DDG_SNIPPET.findall(page)]
    rows: list[dict[str, str]] = []
    for index, (href, title_html) in enumerate(links[:6]):
        title = _plain(title_html)
        snippet = snippets[index] if index < len(snippets) else ""
        url = _unwrap_ddg(href)
        if not title and not snippet:
            continue
        rows.append({"title": title[:120], "snippet": snippet[:240], "url": url})
    return rows


async def gather_plan_evidence(theme: str, subject: str) -> str:
    """检索公开资料，给每周要求提供依据。失败时返回空串，不编造链接。"""
    topic = subject or ("减重" if theme == "减肥" else "这项技术")
    if theme == "减肥":
        queries = (f"{topic} 科学减重 每周计划", f"{topic} 饮食 运动 官方建议")
    else:
        queries = (f"{topic} 官方文档 入门", f"{topic} 学习路线 实践")
    seen: set[str] = set()
    lines: list[str] = []
    for query in queries:
        for row in await _search_snippets(query):
            key = row["url"] or row["title"]
            if not key or key in seen:
                continue
            seen.add(key)
            bits = [row["title"], row["snippet"]]
            if row["url"]:
                bits.append(row["url"])
            lines.append(" ".join(bit for bit in bits if bit)[:420])
            if len(lines) >= 8:
                return "\n".join(lines)
    return "\n".join(lines)


def _clean_line(text: str, limit: int) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:limit]


def _requirements_of(raw: Any) -> list[str]:
    items: list[str] = []
    if not isinstance(raw, list):
        return items
    for item in raw:
        line = _clean_line(item if isinstance(item, str) else "", 80)
        if line and line not in items:
            items.append(line)
    return items[:5]


def _sources_of(raw: Any, evidence: str) -> list[str]:
    if not isinstance(raw, list) or not evidence:
        return []
    kept: list[str] = []
    for item in raw:
        url = str(item or "").strip()
        if url.startswith("http") and url in evidence and url not in kept:
            kept.append(url[:300])
    return kept[:4]


def normalize_week_specs(data: dict[str, Any], count: int, evidence: str = "") -> list[dict[str, Any]]:
    """收成指定周数的任务清单。每周要有题面、至少两条要求和验收标准。"""
    raw = data.get("weeks") if isinstance(data, dict) else None
    specs: list[dict[str, Any]] = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            title = _clean_line(item.get("title") or item.get("point") or "", 22)
            title = re.sub(r"^第\s*\d+\s*周[：:\s]*", "", title).strip()
            requirements = _requirements_of(item.get("requirements") or item.get("tasks"))
            acceptance = _clean_line(item.get("acceptance") or item.get("deliverable") or "", 80)
            if not title or len(requirements) < 2 or title in {row["title"] for row in specs}:
                continue
            if not acceptance:
                acceptance = requirements[0]
            specs.append(
                {
                    "title": title,
                    "requirements": requirements,
                    "acceptance": acceptance,
                    "sources": _sources_of(item.get("sources"), evidence),
                }
            )
    if len(specs) < count:
        raise ValueError(f"任务清单不足 {count} 周（得到 {len(specs)}）")
    return specs[:count]


def plan_is_thin(study: dict[str, Any] | None) -> bool:
    """没有具体要求，或标题只是「某某 第N周」，就还不是一份方案。"""
    weeks = [week for week in (study or {}).get("weeks") or [] if isinstance(week, dict)]
    if not weeks:
        return True
    weak = 0
    for week in weeks:
        requirements = [str(item).strip() for item in (week.get("requirements") or []) if str(item).strip()]
        title = str(week.get("title") or "")
        if len(requirements) < 2 or _PLACEHOLDER_TITLE.search(title):
            weak += 1
    return weak * 2 >= len(weeks)


def normalize_week_points(data: dict[str, Any], count: int = 8) -> list[str]:
    """把模型返回收成指定周数、彼此不重复的每周要点。"""
    raw = data.get("points") if isinstance(data, dict) else None
    if raw is None and isinstance(data, dict):
        raw = data.get("weeks")
    items: list[str] = []
    if isinstance(raw, list):
        for item in raw:
            title = ""
            if isinstance(item, str):
                title = item.strip()
            elif isinstance(item, dict):
                title = str(item.get("title") or item.get("point") or "").strip()
            title = re.sub(r"\s+", " ", title).strip()[:16]
            if title and title not in items:
                items.append(title)
    if len(items) < count:
        raise ValueError(f"学习要点不足 {count} 条（得到 {len(items)}）")
    return items[:count]


def _as_date(raw: Any) -> date | None:
    text = str(raw or "")[:10]
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _set_span(week: dict[str, Any], start: date) -> None:
    week["started_on"] = start.isoformat()
    week["due_on"] = (start + timedelta(days=6)).isoformat()


async def propose_week_specs(goal: GoalRow, client: Any) -> list[dict[str, Any]]:
    prefs = _prefs(goal)
    count = week_count_of(prefs)
    tech = subject_of(prefs, str(goal.title or "")) or "这件事"
    try:
        hours = max(1, int(float(prefs.get("weekly_hours") or goal.weekly_hours or 5)))
    except (TypeError, ValueError):
        hours = 5
    level = resolve_level(str(prefs.get("current_level") or ""))
    theme = goal_theme(prefs)
    evidence = await gather_plan_evidence(theme, tech)
    data = await client.complete_json(
        _POINT_SYSTEM,
        (
            f"目标类型：{theme}\n具体内容：{tech}\n周数：{count}\n每周小时数：{hours}\n当前程度：{level}\n"
            f"检索摘录：\n{evidence or '（这次没有检索到摘录）'}"
        ),
        temperature=0.2,
        max_tokens=4096,
    )
    return normalize_week_specs(data if isinstance(data, dict) else {}, count, evidence)


async def propose_week_points(goal: GoalRow, client: Any) -> list[str]:
    specs = await propose_week_specs(goal, client)
    return [str(item["title"]) for item in specs]


def _spec_of(point: Any) -> dict[str, Any]:
    if isinstance(point, dict):
        title = _clean_line(point.get("title") or "", 22) or "本周要求"
        requirements = _requirements_of(point.get("requirements"))
        acceptance = _clean_line(point.get("acceptance") or "", 80) or (requirements[0] if requirements else title)
        sources = [url for url in (point.get("sources") or []) if str(url).startswith("http")][:4]
        return {"title": title, "requirements": requirements, "acceptance": acceptance, "sources": sources}
    title = _clean_line(point, 40) or "本周要求"
    return {"title": title, "requirements": [], "acceptance": title, "sources": []}


def build_study_plan(
    goal: GoalRow,
    *,
    today: date | None = None,
    points: list[Any] | None = None,
    specs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    prefs = _prefs(goal)
    supplied = specs if specs is not None else points
    count = len(supplied) if supplied is not None else week_count_of(prefs)
    tech = subject_of(prefs, str(goal.title or "")) or "这件事"
    try:
        hours = max(1, int(float(prefs.get("weekly_hours") or goal.weekly_hours or 5)))
    except (TypeError, ValueError):
        hours = 5
    level = resolve_level(str(prefs.get("current_level") or ""))
    theme = goal_theme(prefs)
    if supplied is None:
        supplied = _points(str(prefs.get("stack_targets") or ""), tech, count)
    supplied = list(supplied)[:count]
    daily_hours = max(1, round(hours / 5))
    start = today or datetime.now(SH_TZ).date()
    weeks = []
    for i, point in enumerate(supplied, 1):
        spec = _spec_of(point)
        requirements = spec["requirements"]
        focus_items = requirements or [spec["title"]]
        days = [
            f"第{i}周第{d}天：用约 {daily_hours} 小时完成「{focus_items[(d - 1) % len(focus_items)]}」。做完后记下结果。"
            for d in range(1, 8)
        ]
        week: dict[str, Any] = {
            "index": i,
            "title": spec["title"],
            "target_level": level,
            "requirements": requirements,
            "acceptance": spec["acceptance"],
            "sources": spec["sources"],
            "deliverable": spec["acceptance"],
            "days": days,
            "status": "pending",
            "note": "",
            "day_done": [],
        }
        if i == 1:
            _set_span(week, start)
        weeks.append(week)
    return {
        "tech": tech,
        "theme": theme,
        "title": long_goal_title(prefs, fallback=tech),
        "weekly_hours": hours,
        "week_count": len(weeks),
        "current_level": level,
        "started_on": start.isoformat(),
        "current_week": 1,
        "weeks": weeks,
    }


def _stored_plan(goal: GoalRow) -> dict[str, Any] | None:
    cfg = goal.life_config or {}
    study = cfg.get("study")
    weeks = study.get("weeks") if isinstance(study, dict) else None
    if isinstance(weeks, list) and weeks:
        return study
    return None


def ensure_clocks(study: dict[str, Any]) -> dict[str, Any]:
    """旧清单没有每周起止日时，只给当前周补上，后面的周等验收通过后再开始。"""
    weeks = study.get("weeks") or []
    base = _as_date(study.get("started_on")) or datetime.now(SH_TZ).date()
    current = int(study.get("current_week") or 1)
    for week in weeks:
        if not isinstance(week, dict):
            continue
        week.setdefault("day_done", [])
        index = int(week.get("index") or 0)
        if index == current and not week.get("started_on"):
            _set_span(week, base + timedelta(days=7 * (index - 1)))
        if index < current and week.get("status") == "passed" and not week.get("started_on"):
            _set_span(week, base + timedelta(days=7 * (index - 1)))
    return study


def merge_progress(previous: dict[str, Any], fresh: dict[str, Any]) -> dict[str, Any]:
    """换上具体要求时，保留已经验收过的周和每天的完成记录。"""
    old = {int(week.get("index") or 0): week for week in previous.get("weeks") or [] if isinstance(week, dict)}
    for week in fresh.get("weeks") or []:
        src = old.get(int(week.get("index") or 0))
        if not src:
            continue
        for key in ("status", "note", "started_on", "due_on", "day_done"):
            if src.get(key) not in (None, "", []):
                week[key] = src[key]
    fresh["current_week"] = int(previous.get("current_week") or fresh.get("current_week") or 1)
    if previous.get("started_on"):
        fresh["started_on"] = previous["started_on"]
    return fresh


def ensure_plan(goal: GoalRow) -> dict[str, Any]:
    stored = _stored_plan(goal)
    if stored is not None:
        return ensure_clocks(stored)
    return build_study_plan(goal)


async def ensure_study(goal: GoalRow, client: Any) -> dict[str, Any]:
    """已有具体任务清单则沿用；空泛的占位清单会按检索摘录重写，并保留验收进度。"""
    stored = _stored_plan(goal)
    if stored is not None and not plan_is_thin(stored):
        return ensure_clocks(stored)
    try:
        specs = await propose_week_specs(goal, client)
        fresh = build_study_plan(goal, specs=specs)
    except Exception as exc:  # noqa: BLE001
        log.warning("learn plan skipped goal=%s err=%s", getattr(goal, "id", ""), exc)
        if stored is not None:
            return ensure_clocks(stored)
        raise
    if stored is not None:
        fresh = merge_progress(stored, fresh)
    return fresh


def current_week(study: dict[str, Any]) -> dict[str, Any] | None:
    idx = int(study.get("current_week") or 1)
    for week in study.get("weeks") or []:
        if int(week.get("index") or 0) == idx:
            return week
    return None


def focus_for_today(study: dict[str, Any], today: date) -> str:
    week = current_week(study)
    if not week:
        return "学习计划已经结束。"
    started = _as_date(week.get("started_on")) or _as_date(study.get("started_on")) or today
    day_in_week = min(6, max(0, (today - started).days))
    requirements = [str(item) for item in (week.get("requirements") or []) if str(item).strip()]
    days = week.get("days") or []
    if requirements:
        focus = requirements[min(day_in_week, len(requirements) - 1)]
    elif days:
        focus = days[min(day_in_week, len(days) - 1)]
    else:
        focus = week.get("title")
    return (
        f"目标：{study.get('title') or study.get('tech')}\n"
        f"第 {week.get('index')} 周：{week.get('title')}\n"
        f"本周验收：{week.get('acceptance') or week.get('deliverable')}\n"
        f"今日重点：{focus}\n"
        "每天可以提交今日完成。这一周结束时打开任务清单验收。"
    )


def week_needs_review(study: dict[str, Any], today: date) -> bool:
    """到了本周截止日仍未通过，就请人验收。"""
    week = current_week(study)
    if not week or week.get("status") == "passed":
        return False
    due = _as_date(week.get("due_on"))
    if due is None:
        started = _as_date(week.get("started_on")) or _as_date(study.get("started_on"))
        if started is None:
            return False
        due = started + timedelta(days=6)
    return today >= due


def submit_day(study: dict[str, Any], today: date) -> dict[str, Any]:
    """当天提交完成。不结束这一周，后续周仍等本周验收通过后才开始。"""
    week = current_week(study)
    if not week:
        raise ValueError("学习计划已经结束")
    started = _as_date(week.get("started_on"))
    if started is None or today < started:
        raise ValueError("这一周还没开始")
    done = [str(item) for item in (week.get("day_done") or [])]
    key = today.isoformat()
    if key not in done:
        done.append(key)
    week["day_done"] = done
    return study


def apply_review(
    study: dict[str, Any],
    *,
    passed: bool,
    note: str,
    today: date | None = None,
    week_index: int | None = None,
) -> dict[str, Any]:
    """验收当前周。完成则下一周从今天起算；未完成则本周和后面的安排顺延 7 天。"""
    today = today or datetime.now(SH_TZ).date()
    current = int(study.get("current_week") or 1)
    target = int(week_index or current)
    if target != current:
        raise ValueError("只能验收当前这一周")
    week = current_week(study)
    if not week:
        return study
    note = (note or "").strip()[:300]
    weeks: list[dict[str, Any]] = list(study.get("weeks") or [])
    if passed:
        week["status"] = "passed"
        week["note"] = note
        nxt = current + 1
        study["current_week"] = nxt
        for item in weeks:
            if int(item.get("index") or 0) == nxt:
                _set_span(item, today)
                item["status"] = "pending"
        study["weeks"] = weeks
        return study
    week["status"] = "pending"
    week["note"] = note or "本周未完成"
    due = _as_date(week.get("due_on"))
    if due is None:
        started = _as_date(week.get("started_on")) or today
        due = started + timedelta(days=6)
    week["due_on"] = (due + timedelta(days=7)).isoformat()
    for item in weeks:
        if int(item.get("index") or 0) <= current:
            continue
        started = _as_date(item.get("started_on"))
        item_due = _as_date(item.get("due_on"))
        if started:
            item["started_on"] = (started + timedelta(days=7)).isoformat()
        if item_due:
            item["due_on"] = (item_due + timedelta(days=7)).isoformat()
    study["weeks"] = weeks
    return study


def plan_finished(study: dict[str, Any]) -> bool:
    weeks = study.get("weeks") or []
    return bool(weeks) and all(w.get("status") == "passed" for w in weeks)


def format_checklist(study: dict[str, Any]) -> str:
    lines = [f"{study.get('title') or study.get('tech')} 任务清单", ""]
    for week in study.get("weeks") or []:
        state = {"pending": "未验收", "passed": "已通过"}.get(str(week.get("status")), "未验收")
        span = ""
        if week.get("started_on") and week.get("due_on"):
            span = f" {week.get('started_on')} 至 {week.get('due_on')}"
        lines.append(f"第{week.get('index')}周（{state}）{week.get('title')}{span}")
        for requirement in week.get("requirements") or []:
            lines.append(f"- {requirement}")
        if week.get("acceptance"):
            lines.append(f"验收：{week.get('acceptance')}")
        lines.append("")
    lines.append("每天可以提交今日完成。每周单独验收。未完成会把这一周和后面的时间顺延。")
    return "\n".join(lines).strip()
