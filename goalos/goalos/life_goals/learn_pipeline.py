"""长期目标：按周排期。手写目标，由模型判断类型。每周一件交付，只核对本周。"""

from __future__ import annotations

import asyncio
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
THEMES = ("学技术", "减肥", "生活", "其他")

_TITLE_SYSTEM = """你是 GoalOS 的长期目标命名。根据用户手写的目标判断类型，并给出任务名括号里的短句。
只输出一个 JSON 对象，不要 Markdown：
{"theme":"学技术或减肥或生活或其他","phrase":"括号内短句"}

规则：
- phrase 直接接在周数后面，例如「8周学agent」「12周减肥10kg」。不要写周数，不要加括号。
- 学技术：写成「学」加技术名。去掉「一门」「技术」「学习」等套话。例如「学一门技术agent」写成「学agent」。
- 减肥：写成「减肥」加数量和单位，单位照用户原文保留。例如「减肥10kg」。没有数量就写「减肥」。
- 生活或其他：用不超过 12 个字的目标本身，不要加「学」。
- theme 由内容决定。学技术、减肥、作息习惯、阅读等都要区分开。"""

_POINT_SYSTEM = """你是 GoalOS 的长期目标带教。根据手写目标、周数和检索摘录，写出一条前后衔接的任务清单。每周仍然只完成一件事，但这件事要写成能照着做的关键步骤，不要一句口号。

学技术时按「能跑起来、核心对象、最小可用、串成作品」安排。每周点名工具、命令或接口、要改的对象，以及看得见的结果，并写明它用到上一周留下的产物。
减肥时按周写饮食、活动、称重和记录，给出份量、次数或时长，不要写成技术课。
生活习惯按周写一个能当天核对的行为，写清触发时机和完成标准。

只输出一个 JSON 对象，不要 Markdown：
{"weeks":[{"title":"本周题目","requirement":"这一周应该完成的一件事","acceptance":"怎样算完成","focuses":["第1天重点","第2天重点","第3天重点","第4天重点","第5天重点","第6天重点","第7天重点"],"sources":["https://只从摘录里出现过的链接"]}]}

要求：
- weeks 条数与用户给出的周数完全一致。整份清单覆盖该目标的关键能力，由浅到深，不能四周都停在安装或概念。
- title 是这件事本身，不超过 22 个字，不要写成「第N周」。
- 每周只有一条 requirement，90 到 160 个字。用逗号或分号串起 3 到 4 个关键步骤：做什么、用什么、得到什么。必须出现具体对象，例如命令、文件、接口、食物、次数或数值。
- 后一周的第一步要使用前一周的产物。最后一周把前面的产物合成一个可以演示或核对的结果。
- focuses 必须是 7 条，对应这一周的 7 天。每天一条，把 requirement 里的步骤拆开，彼此不能重复，不超过 40 个字。
- 禁止空泛句子，例如「学习基础」「了解概念」「继续练习」「掌握核心」「深入理解」。
- acceptance 用一句话写本周可核对的结果，不超过 60 个字。
- sources 只能填写检索摘录里出现过的 http 链接；摘录没有就给空数组。不要编造链接。
- 有摘录时只引用能支持该周任务的原文。优先使用其中明确出现的工具、章节、命令和方法。不要补写未提及的版本、接口参数或来源观点。
- 自拟的练习数据、任务数量和时间安排是建议，用“练习”或“建议”标明，不能归为来源结论。摘录为空时不引用资料。"""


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


def goal_text_of(prefs: dict[str, Any] | None, fallback: str = "") -> str:
    data = prefs or {}
    return str(data.get("goal_text") or data.get("tech_name") or fallback or "").strip()[:80]


def phrase_for_goal(text: str) -> tuple[str, str]:
    """模型不可用时，从手写目标里取出类型和括号短句。"""
    raw = re.sub(r"\s+", "", (text or "").strip())
    if re.search(r"减肥|减重|减脂", raw):
        found = re.search(r"(\d+(?:\.\d+)?)(kg|公斤|斤|千克)", raw, re.I)
        if not found:
            return "减肥", "减肥"
        unit = found.group(2)
        if unit.lower() == "kg":
            unit = "kg"
        return "减肥", f"减肥{found.group(1)}{unit}"
    life = any(word in raw for word in ("早睡", "阅读", "跑步", "习惯", "喝水", "冥想", "戒烟"))
    raw = re.sub(r"^(?:请)?(?:帮我|给我|我想要?|我要)?(?:制定|规划|做|设计)?(?:一[份个套])?", "", raw)
    raw = re.sub(r"(?:的)?(?:学习)?(?:计划|路线图|方案)[。！!]*$", "", raw)
    name = re.sub(r"^学(习)?(一门)?(技术)?", "", raw).strip("，,。")
    if life:
        return "生活", (name or raw or "生活习惯")[:12]
    return "学技术", f"学{name or '技术'}"[:24]


def goal_theme(prefs: dict[str, Any] | None) -> str:
    theme = str((prefs or {}).get("goal_theme") or "").strip()
    if theme in THEMES:
        return theme
    return phrase_for_goal(goal_text_of(prefs))[0]


def subject_of(prefs: dict[str, Any] | None, fallback: str = "") -> str:
    return goal_text_of(prefs, fallback)


def _accept_phrase(theme: str, phrase: str, text: str) -> str:
    cleaned = re.sub(r"\s+", "", phrase or "")
    cleaned = re.sub(r"^\d+周", "", cleaned).strip("()（）")
    if theme == "减肥":
        if "减肥" not in cleaned:
            return phrase_for_goal(text if "减肥" in text else f"减肥{text}")[1]
        return cleaned[:24]
    if theme == "学技术":
        if not cleaned.startswith("学"):
            cleaned = f"学{cleaned}"
        return cleaned[:24] or "学技术"
    return (cleaned or phrase_for_goal(text)[1])[:24]


def long_goal_title(prefs: dict[str, Any] | None, *, fallback: str = "") -> str:
    """工作台显示名：8周学agent 或 12周减肥10kg。"""
    weeks = week_count_of(prefs)
    phrase = str((prefs or {}).get("title_phrase") or "").strip()
    if not phrase:
        phrase = phrase_for_goal(goal_text_of(prefs, fallback))[1]
    phrase = phrase.strip("()（） ") or "长期目标"
    return f"{weeks}周{phrase}"


def daily_focus_enabled(prefs: dict[str, Any] | None) -> bool:
    raw = (prefs or {}).get("daily_focus")
    if isinstance(raw, str):
        return raw.strip().lower() in {"1", "true", "yes", "on", "开启", "是"}
    return bool(raw)


async def prepare_long_goal_prefs(prefs: dict[str, Any], client: Any) -> dict[str, Any]:
    """用手写目标让模型决定类型和任务名短句。失败时用手写内容兜底。"""
    text = goal_text_of(prefs)
    theme, phrase = phrase_for_goal(text)
    try:
        data = await client.complete_json(
            _TITLE_SYSTEM,
            f"周数：{week_count_of(prefs)}\n目标：{text}",
            temperature=0.1,
            max_tokens=200,
        )
        if isinstance(data, dict):
            got = str(data.get("theme") or "").strip()
            if got in THEMES:
                theme = got
            phrase = _accept_phrase(theme, str(data.get("phrase") or ""), text)
    except Exception as exc:  # noqa: BLE001
        log.warning("long goal title fallback err=%s", exc)
        phrase = _accept_phrase(theme, phrase, text)
    out = dict(prefs)
    out["goal_text"] = text
    out["tech_name"] = text
    out["goal_theme"] = theme
    out["title_phrase"] = phrase
    return out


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
    url = url.split("#", 1)[0]
    return url if len(url) <= 300 else ""


_PAGE_NOISE = re.compile(r"(?is)<(script|style|noscript|svg|iframe)[^>]*>.*?</\1>")


def evidence_queries(theme: str, subject: str) -> tuple[str, ...]:
    """按目标类型准备检索词：官方依据、关键内容和可执行路线各查一次。"""
    topic = (subject or "").strip() or ("减重" if theme == "减肥" else "这项技术")
    if theme == "减肥":
        return (
            f"{topic} 膳食指南 每周",
            f"{topic} 运动 体重记录 官方建议",
            f"{topic} 科学减重 阶段安排",
        )
    if theme == "学技术":
        return (
            f"{topic} official documentation getting started",
            f"{topic} 核心概念 关键接口",
            f"{topic} 学习路线 动手项目",
        )
    return (
        f"{topic} 可执行方法",
        f"{topic} 每周安排 习惯",
    )


def _readable_excerpt(page: str, limit: int = 520) -> str:
    page = _PAGE_NOISE.sub(" ", page or "")
    main = re.search(r"(?is)<(main|article)\b[^>]*>(.*?)</\1>", page)
    text = _plain(re.sub(r"(?is)<(nav|header|footer|aside)\b[^>]*>.*?</\1>", " ", main[2] if main else page))
    if len(text) < 80:
        return ""
    return text[:limit]


async def _search_snippets(query: str, client: httpx.AsyncClient) -> list[dict[str, str]]:
    try:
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
    for index, (href, title_html) in enumerate(links[:5]):
        title = _plain(title_html)
        snippet = snippets[index] if index < len(snippets) else ""
        url = _unwrap_ddg(href)
        if not title and not snippet:
            continue
        rows.append({"title": title[:120], "snippet": snippet[:320], "url": url})
    return rows


async def _page_excerpt(url: str, client: httpx.AsyncClient) -> str:
    if not url.startswith("http") or url.lower().endswith((".pdf", ".zip", ".png", ".jpg")):
        return ""
    try:
        resp = await client.get(url, headers={"User-Agent": "Mozilla/5.0"})
        if resp.status_code >= 400:
            return ""
        kind = (resp.headers.get("content-type") or "").lower()
        if kind and "html" not in kind and "text" not in kind:
            return ""
        return _readable_excerpt(resp.text)
    except Exception as exc:  # noqa: BLE001
        log.info("learn page skipped url=%s err=%s", url[:120], exc)
        return ""


async def gather_plan_evidence_local(theme: str, subject: str) -> str:
    """检索公开资料并读开关键页面，给每周要求提供依据。失败时返回空串，不编造链接。"""
    seen: set[str] = set()
    rows: list[dict[str, str]] = []
    async with httpx.AsyncClient(timeout=4, follow_redirects=True) as client:
        async def search(query):
            try:
                async with asyncio.timeout(4):
                    return await _search_snippets(query, client)
            except TimeoutError:
                return []

        async def read_page(url):
            try:
                async with asyncio.timeout(2.5):
                    return await _page_excerpt(url, client)
            except TimeoutError:
                return ""

        results = await asyncio.gather(*(search(q) for q in evidence_queries(theme, subject)))
        # Interleave sources for fundamentals, practical steps and project work.
        for index in range(max(map(len, results), default=0)):
            for group in results:
                if index < len(group):
                    row = group[index]
                    key = row["url"] or row["title"]
                    if key and key not in seen:
                        seen.add(key)
                        rows.append(row)
        pages = [r for r in rows if r["url"]][:5]
        excerpts = await asyncio.gather(*(read_page(r["url"]) for r in pages))
        for row, excerpt in zip(pages, excerpts):
            row["excerpt"] = excerpt
    lines = []
    for row in rows:
        # Keep the complete URL in both the generation context and the evaluation pool.
        lead = " ".join((row["title"], row["url"], row["snippet"][:210]))
        lines.append((lead + " " + row.get("excerpt", "")).strip()[:900])
    from goalos.observability.quality import record_context
    record_context(subject, lines)
    return "\n".join(lines[:5])


async def gather_plan_evidence(theme: str, subject: str) -> str:
    from goalos.life_goals.tool_bridge import learn_evidence

    via = await learn_evidence(theme, subject)
    if via is not None:
        return via
    return await gather_plan_evidence_local(theme, subject)


def _clean_line(text: str, limit: int) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:limit]


def _requirements_of(raw: Any) -> list[str]:
    items: list[str] = []
    if isinstance(raw, str):
        raw = [raw]
    elif isinstance(raw, dict):
        raw = [raw.get("text") or raw.get("requirement") or raw.get("step") or raw.get("content") or ""]
    if not isinstance(raw, list):
        return items
    for item in raw:
        if isinstance(item, dict):
            item = item.get("text") or item.get("requirement") or item.get("step") or item.get("content") or ""
        line = _clean_line(item if isinstance(item, str) else "", 180)
        if line and line not in items:
            items.append(line)
    return items[:1]


def _focuses_of(raw: Any, requirement: str) -> list[str]:
    items: list[str] = []
    if isinstance(raw, list):
        for item in raw:
            line = _clean_line(item if isinstance(item, str) else "", 80)
            if line and line not in items:
                items.append(line)
    if not items and requirement:
        items = [requirement]
    return items[:7]


def _sources_of(raw: Any, evidence: str) -> list[str]:
    if not isinstance(raw, list) or not evidence:
        return []
    kept: list[str] = []
    for item in raw:
        url = str(item or "").strip()
        if url.startswith(("https://", "http://")) and url in evidence.split() and url not in kept:
            kept.append(url)
    return kept[:4]


_VAGUE_REQUIREMENT = ("学习基础", "了解概念", "继续练习", "掌握核心", "深入理解", "熟悉一下")


def _shallow_requirement(text: str) -> bool:
    """一句过短、步骤太少或空泛的要求，还撑不起一周。"""
    line = re.sub(r"\s+", "", text or "")
    if len(line) < 72:
        return True
    if len(re.findall(r"[，,；;]", line)) < 2:
        return True
    return any(word in line for word in _VAGUE_REQUIREMENT)


def normalize_week_specs(data: dict[str, Any], count: int, evidence: str = "") -> list[dict[str, Any]]:
    """收成指定周数的任务清单。每周一条写清关键步骤的要求，并带验收标准。"""
    raw = data.get("weeks") if isinstance(data, dict) else None
    specs: list[dict[str, Any]] = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            title = _clean_line(item.get("title") or item.get("point") or "", 22)
            title = re.sub(r"^第\s*\d+\s*周[：:\s]*", "", title).strip()
            requirements = _requirements_of(
                item.get("requirement") or item.get("requirements") or item.get("tasks") or item.get("task") or item.get("content")
            )
            acceptance = _clean_line(item.get("acceptance") or item.get("deliverable") or "", 80)
            if not requirements and acceptance:
                requirements = [acceptance]
            if not title or not requirements or title in {row["title"] for row in specs}:
                continue
            if not acceptance:
                acceptance = requirements[0]
            specs.append(
                {
                    "title": title,
                    "requirements": requirements,
                    "acceptance": acceptance,
                    "focuses": _focuses_of(item.get("focuses"), requirements[0]),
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
        if not requirements or _shallow_requirement(requirements[0]) or _PLACEHOLDER_TITLE.search(title):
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
    theme = goal_theme(prefs)
    from goalos.observability.execution import operation

    with operation("learning.search", "检索学习资料并阅读原文", kind="retriever") as result:
        try:
            async with asyncio.timeout(8):
                evidence = await gather_plan_evidence(theme, f"{tech} {prefs.get('language') or ''}".strip())
        except TimeoutError:
            evidence = ""
        result["summary"] = f"引用 {len(evidence.splitlines())} 条摘录" if evidence else "没有可用摘录，按通用知识规划"
    lang = str(prefs.get("language") or "").strip() or "未指定"
    prompt = (
        f"目标类型：{theme}\n目标：{tech}\n周数：{count}\n主要语言：{lang}\n"
        f"已确认条件：{prefs}。根据当前水平、时间与验收目标安排，不要改变周期。\n"
        f"检索摘录：\n{evidence or '（这次没有检索到摘录）'}"
    )
    last: Exception | None = None
    for _ in range(2):
        try:
            data = await client.complete_json(
                _POINT_SYSTEM,
                prompt,
                temperature=0.2,
                max_tokens=min(16384, max(4096, count * 650)),
                model=client.model,
            )
            return normalize_week_specs(data if isinstance(data, dict) else {}, count, evidence)
        except ValueError as exc:
            last = exc
    raise last or ValueError(f"任务清单不足 {count} 周（得到 0）")


async def propose_week_points(goal: GoalRow, client: Any) -> list[str]:
    specs = await propose_week_specs(goal, client)
    return [str(item["title"]) for item in specs]


def _spec_of(point: Any) -> dict[str, Any]:
    if isinstance(point, dict):
        title = _clean_line(point.get("title") or "", 22) or "本周要求"
        requirements = _requirements_of(point.get("requirement") or point.get("requirements"))
        acceptance = _clean_line(point.get("acceptance") or "", 80) or (requirements[0] if requirements else title)
        sources = [url for url in (point.get("sources") or []) if str(url).startswith("http")][:4]
        focuses = _focuses_of(point.get("focuses"), requirements[0] if requirements else title)
        return {
            "title": title,
            "requirements": requirements,
            "acceptance": acceptance,
            "focuses": focuses,
            "sources": sources,
        }
    title = _clean_line(point, 40) or "本周要求"
    return {"title": title, "requirements": [], "acceptance": title, "focuses": [title], "sources": []}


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
    theme = goal_theme(prefs)
    if supplied is None:
        supplied = _points(str(prefs.get("stack_targets") or ""), tech, count)
    supplied = list(supplied)[:count]
    start = today or datetime.now(SH_TZ).date()
    weeks = []
    for i, point in enumerate(supplied, 1):
        spec = _spec_of(point)
        requirements = spec["requirements"]
        focuses = spec["focuses"] or requirements or [spec["title"]]
        days = [f"第{i}周第{d}天：{focuses[d - 1]}" for d in range(1, len(focuses) + 1)]
        week: dict[str, Any] = {
            "index": i,
            "title": spec["title"],
            "requirements": requirements,
            "acceptance": spec["acceptance"],
            "focuses": focuses,
            "sources": spec["sources"],
            "deliverable": spec["acceptance"],
            "days": days,
            "status": "pending",
            "outcome": "",
            "note": "",
            "day_done": [],
            "sent_focuses": [],
        }
        _set_span(week, start + timedelta(days=7 * (i - 1)))
        week["planned_due_on"] = week["due_on"]
        weeks.append(week)
    return {
        "tech": tech,
        "theme": theme,
        "title": long_goal_title(prefs, fallback=tech),
        "week_count": len(weeks),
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
    """每一周都有起止日。缺的周从上一周结束的次日补上，已排好的不改。"""
    weeks = [week for week in study.get("weeks") or [] if isinstance(week, dict)]
    base = _as_date(study.get("started_on")) or datetime.now(SH_TZ).date()
    cursor = base
    for week in weeks:
        week.setdefault("day_done", [])
        week.setdefault("sent_focuses", [])
        week.setdefault("outcome", "")
        if week.get("started_on") and week.get("due_on"):
            if not week.get("planned_due_on"):
                week["planned_due_on"] = week["due_on"]
            nxt = _as_date(week.get("due_on"))
            cursor = (nxt + timedelta(days=1)) if nxt else cursor
            continue
        _set_span(week, cursor)
        week["planned_due_on"] = week["due_on"]
        cursor = cursor + timedelta(days=7)
    return study


def roll_open_week(study: dict[str, Any], today: date) -> dict[str, Any]:
    """本周过了原定结束日还没核对：结束日改到今天，状态记为未完成。后面的周先不动。"""
    study = ensure_clocks(study)
    week = current_week(study)
    if not week or week.get("status") == "passed":
        return study
    planned = _as_date(week.get("planned_due_on")) or _as_date(week.get("due_on"))
    if planned and today > planned:
        week["due_on"] = today.isoformat()
        week["outcome"] = "missed"
    return study


def merge_progress(previous: dict[str, Any], fresh: dict[str, Any]) -> dict[str, Any]:
    """换上具体要求时，保留已经验收过的周和每天的完成记录。"""
    old = {int(week.get("index") or 0): week for week in previous.get("weeks") or [] if isinstance(week, dict)}
    for week in fresh.get("weeks") or []:
        src = old.get(int(week.get("index") or 0))
        if not src:
            continue
        for key in ("status", "note", "started_on", "due_on", "planned_due_on", "day_done", "outcome", "reviewed_on", "sent_focuses"):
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
        return roll_open_week(stored, datetime.now(SH_TZ).date())
    try:
        specs = await propose_week_specs(goal, client)
        fresh = build_study_plan(goal, specs=specs)
    except Exception as exc:  # noqa: BLE001
        log.warning("learn plan skipped goal=%s err=%s", getattr(goal, "id", ""), exc)
        if stored is not None:
            return roll_open_week(stored, datetime.now(SH_TZ).date())
        raise
    if stored is not None:
        fresh = merge_progress(stored, fresh)
    return roll_open_week(fresh, datetime.now(SH_TZ).date())


def current_week(study: dict[str, Any]) -> dict[str, Any] | None:
    idx = int(study.get("current_week") or 1)
    for week in study.get("weeks") or []:
        if int(week.get("index") or 0) == idx:
            return week
    return None


def open_focus(study: dict[str, Any], today: date) -> str | None:
    """当天要发的一条重点。超时、已发过、或这一周的重点已经发完，就不再发。"""
    week = current_week(study)
    if not week or week.get("status") == "passed" or week.get("outcome") == "missed":
        return None
    started = _as_date(week.get("started_on"))
    planned = _as_date(week.get("planned_due_on")) or _as_date(week.get("due_on"))
    if started is None or today < started or (planned is not None and today > planned):
        return None
    focuses = [str(item).strip() for item in (week.get("focuses") or []) if str(item).strip()]
    if not focuses:
        focuses = [str(item).strip() for item in (week.get("requirements") or []) if str(item).strip()]
    if not focuses:
        title = str(week.get("title") or "").strip()
        focuses = [title] if title else []
    day_index = (today - started).days
    if day_index < 0 or day_index >= len(focuses):
        return None
    focus = focuses[day_index]
    sent = [str(item) for item in (week.get("sent_focuses") or [])]
    if focus in sent:
        return None
    return focus


def focus_for_today(study: dict[str, Any], today: date) -> str:
    focus = open_focus(study, today)
    if not focus:
        return ""
    week = current_week(study) or {}
    requirement = ""
    requirements = [str(item).strip() for item in (week.get("requirements") or []) if str(item).strip()]
    if requirements:
        requirement = requirements[0]
    lines = [
        f"目标：{study.get('title') or study.get('tech')}",
        f"第 {week.get('index')} 周：{week.get('title')}",
    ]
    if requirement:
        lines.append(f"本周要完成：{requirement}")
    lines.append(f"今日重点：{focus}")
    return "\n".join(lines)


def mark_focus_sent(study: dict[str, Any], focus: str) -> dict[str, Any]:
    week = current_week(study)
    if not week or not focus:
        return study
    sent = [str(item) for item in (week.get("sent_focuses") or [])]
    if focus not in sent:
        sent.append(focus)
    week["sent_focuses"] = sent
    return study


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
    note: str = "",
    today: date | None = None,
    week_index: int | None = None,
) -> dict[str, Any]:
    """只核对本周。提前、按期、超时都从提交当天重排后面每一周，一周一个区间。"""
    today = today or datetime.now(SH_TZ).date()
    study = ensure_clocks(study)
    current = int(study.get("current_week") or 1)
    target = int(week_index or current)
    if target != current:
        raise ValueError("只能核对本周")
    if not passed:
        raise ValueError("这一周还没完成。过了结束日会记为未完成，完成后再核对。")
    week = current_week(study)
    if not week:
        return study
    planned = _as_date(week.get("planned_due_on")) or _as_date(week.get("due_on")) or today
    if today < planned:
        week["outcome"] = "early"
    elif today > planned:
        week["outcome"] = "late"
    else:
        week["outcome"] = "done"
    week["status"] = "passed"
    week["note"] = (note or "").strip()[:300]
    week["reviewed_on"] = today.isoformat()
    week["due_on"] = today.isoformat()
    cursor = today
    weeks: list[dict[str, Any]] = list(study.get("weeks") or [])
    for item in weeks:
        if int(item.get("index") or 0) <= current:
            continue
        _set_span(item, cursor)
        item["planned_due_on"] = item["due_on"]
        item["status"] = "pending"
        item["outcome"] = ""
        cursor = cursor + timedelta(days=7)
    study["current_week"] = current + 1
    study["weeks"] = weeks
    return study


def plan_finished(study: dict[str, Any]) -> bool:
    weeks = study.get("weeks") or []
    return bool(weeks) and all(w.get("status") == "passed" for w in weeks)


_OUTCOME_LABEL = {
    "early": "提前完成",
    "done": "完成",
    "late": "超时完成",
    "missed": "未完成",
}


def format_checklist(study: dict[str, Any]) -> str:
    lines = [f"{study.get('title') or study.get('tech')} 任务清单", ""]
    current = int(study.get("current_week") or 1)
    for week in study.get("weeks") or []:
        outcome = _OUTCOME_LABEL.get(str(week.get("outcome") or ""))
        if not outcome and int(week.get("index") or 0) < current and week.get("status") == "passed":
            outcome = "完成"
        state = f"（{outcome}）" if outcome else ""
        span = ""
        if week.get("started_on") and week.get("due_on"):
            span = f" {week.get('started_on')} 至 {week.get('due_on')}"
        lines.append(f"第{week.get('index')}周{state} {week.get('title')}{span}")
        requirement = ""
        for item in week.get("requirements") or []:
            requirement = str(item).strip()
            if requirement:
                break
        if requirement:
            lines.append(requirement)
        if week.get("acceptance") and week["acceptance"] != requirement:
            lines.append(f"验收 · {week['acceptance']}")
        for url in week.get("sources") or []:
            lines.append(url)
        lines.append("")
    return "\n".join(lines).strip()
