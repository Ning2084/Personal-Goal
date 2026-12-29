"""把本期条目和上一期快照比较。有延续时写成第一章；没有上期则不写对比。"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

_CN = "一二三四五六七八九"


def _norm(text: str) -> str:
    return "".join(str(text or "").lower().split())


def item_key(item: dict[str, Any]) -> str:
    urls = item.get("urls") or []
    if urls:
        first = urls[0]
        url = first.get("url") if isinstance(first, str) else (first.get("url") if isinstance(first, dict) else "")
        if url:
            return f"url:{url.strip()}"
    return f"title:{_norm(str(item.get('title') or item.get('name') or ''))}"


def snapshot_items(meta: dict[str, Any] | None) -> list[dict[str, Any]]:
    raw = (meta or {}).get("items") or []
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("name") or "").strip()
        if not title:
            continue
        urls = []
        for src in item.get("urls") or []:
            if isinstance(src, str) and src.strip():
                urls.append({"url": src.strip(), "platform": ""})
            elif isinstance(src, dict) and str(src.get("url") or "").strip():
                urls.append(
                    {
                        "url": str(src.get("url")).strip(),
                        "platform": str(src.get("platform") or "").strip(),
                    }
                )
        out.append({"title": title[:180], "urls": urls[:6]})
    return out


def _item_urls(item: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for src in item.get("urls") or []:
        if isinstance(src, str):
            url = src.strip()
        elif isinstance(src, dict):
            url = str(src.get("url") or "").strip()
        else:
            url = ""
        if url:
            found.append(url)
    return found


def continued_practice_titles(previous: list[dict[str, Any]], current: list[dict[str, Any]]) -> list[str]:
    """上周仍在推进的做法或政策，用上期条目标题，不用本期章节名。

    任一来源链接重合即视为同一做法在延续。传入的快照应只含上一期。
    """
    order: list[str] = []
    by_url: dict[str, str] = {}
    dated: list[tuple[date, dict[str, Any]]] = []
    undated: list[dict[str, Any]] = []
    for snap in previous:
        if not isinstance(snap, dict):
            continue
        begun = snapshot_period_date(snap)
        if begun is None:
            undated.append(snap)
        else:
            dated.append((begun, snap))
    dated.sort(key=lambda pair: pair[0])
    for snap in [item for _, item in dated] + undated:
        for raw in snap.get("items") or []:
            if not isinstance(raw, dict):
                continue
            title = str(raw.get("title") or raw.get("name") or "").strip()
            if not title or title in {"事件列表", "事件详述", "延续", "延续上周"}:
                continue
            if title not in order:
                order.append(title)
            for url in _item_urls(raw):
                by_url[url] = title
    matched: set[str] = set()
    for raw in current:
        if not isinstance(raw, dict):
            continue
        for url in _item_urls(raw):
            title = by_url.get(url)
            if title:
                matched.add(title)
    return [title for title in order if title in matched][:12]


def diff_cycles(previous: list[dict[str, Any]], current: list[dict[str, Any]]) -> dict[str, list[str]]:
    """previous 是最近几期快照（含 items）。延续名单用上期标题。"""
    prior: dict[str, str] = {}
    for snap in previous:
        for item in snap.get("items") or []:
            if isinstance(item, dict):
                key = item_key(item)
                prior[key] = str(item.get("title") or "")
    added: list[str] = []
    current_keys: set[str] = set()
    for item in current:
        key = item_key(item)
        current_keys.add(key)
        title = str(item.get("title") or "")
        if key not in prior:
            added.append(title)
    dropped = [title for key, title in prior.items() if key not in current_keys and title]
    continued = continued_practice_titles(previous, current)
    return {"added": added[:12], "continued": continued, "dropped": dropped[:12]}


_PERIOD_DAY = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def snapshot_period_date(snap: dict[str, Any]) -> date | None:
    """快照 period 形如 2026-11-28 00:00 ~ 2026-12-05 00:00，取起点日。"""
    match = _PERIOD_DAY.search(str(snap.get("period") or ""))
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    return date(year, month, day)


def earlier_schedule_snapshots(previous: list[dict[str, Any]], *, window_start: datetime) -> list[dict[str, Any]]:
    """只保留起点早于本期的周期快照。立即报道和更晚的窗口不算上一期。"""
    current = window_start.astimezone().date()
    kept: list[dict[str, Any]] = []
    for snap in previous:
        if not isinstance(snap, dict) or snap.get("source") == "manual":
            continue
        begun = snapshot_period_date(snap)
        if begun is not None and begun < current:
            kept.append(snap)
    return kept


def has_prior_records(previous: list[dict[str, Any]]) -> bool:
    """快照里至少有一条带标题的旧报道，才有可对比的前期记录。"""
    for snap in previous:
        if not isinstance(snap, dict):
            continue
        for item in snap.get("items") or []:
            if isinstance(item, dict) and str(item.get("title") or item.get("name") or "").strip():
                return True
    return False


def latest_earlier_snapshot(previous: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """只留紧邻的上一期。更早的周期不算「上周」。"""
    dated: list[tuple[date, dict[str, Any]]] = []
    undated: list[dict[str, Any]] = []
    for snap in previous:
        if not isinstance(snap, dict):
            continue
        begun = snapshot_period_date(snap)
        if begun is None:
            undated.append(snap)
        else:
            dated.append((begun, snap))
    if dated:
        dated.sort(key=lambda pair: pair[0])
        return [dated[-1][1]]
    return undated[-1:] if undated else []


def collapse_paragraph(raw: str) -> str:
    """收成一段：去掉标题、序号和换行。"""
    lines: list[str] = []
    for line in (raw or "").replace("\r\n", "\n").split("\n"):
        text = re.sub(r"^[#>*\-\s]+", "", line.strip())
        text = re.sub(r"^[一二三四五六七八九十\d]+[、.．]\s*", "", text)
        text = text.replace("**", "").replace("*", "").strip()
        if text in {"上周对比", "延续", "延续上周"}:
            continue
        if text:
            lines.append(text)
    return "".join(lines).strip()


def format_week_compare(paragraph: str) -> str:
    """第一章「上周对比」紧贴一段正文，标题下不空行。"""
    text = collapse_paragraph(paragraph)
    if not text:
        return ""
    return f"一、上周对比\n{text}"


def _fallback_compare(*, previous: list[str], current: list[str], continued: list[str], added: list[str]) -> str:
    last = "、".join(item for item in previous if item) or "上周已经展开的事项"
    now = "、".join(item for item in current if item) or "本周的新报道"
    kept = "、".join(item for item in continued if item)
    fresh = "、".join(item for item in added if item)
    if kept and fresh:
        return f"上周采取的是{last}。其中{kept}这周仍在继续执行；同时，关注点从这些既有做法转到{fresh}。"
    if kept:
        return f"上周采取的是{last}。这周继续采取同一做法，并在{now}上往下做。"
    return f"上周采取的是{last}。这周关注点已经变化，从上周这些事项转到{now}。"


async def write_week_compare(
    client: Any,
    *,
    previous: list[str],
    current: list[str],
    continued: list[str],
    added: list[str],
) -> str:
    """有上周内容时，用一段话写清延续或关注点转移。模型失败时用条目本身补一段。"""
    last = [item.strip() for item in previous if str(item).strip()]
    now = [item.strip() for item in current if str(item).strip()]
    kept = [item.strip() for item in continued if str(item).strip()]
    fresh = [item.strip() for item in added if str(item).strip()]
    if not last and not now:
        return ""
    system = (
        "你是周期报道编辑，只写「上周对比」的正文。\n"
        "读者要一眼看出：上周采取了什么，这周是继续采取，还是关注点已经换了。\n"
        "必须遵守：\n"
        "1. 只输出一段话。不要标题，不要序号，不要空行，不要 Markdown。\n"
        "2. 只使用给出的上周事项和本周事项，不编造新的会议、数字或政策。\n"
        "3. 仍在推进的：写明上周采取了什么，这周继续采取什么，并点出这周比上周往前的那一步。\n"
        "4. 关注点不同的：写明上周采取了什么，这周关注点从什么转到什么。\n"
        "5. 又延续又有新重点时，放在同一段里。先写仍在继续的，再写关注点从哪转到哪。\n"
        "6. 不要出现「事件列表」「事件详述」「章节」这些字。\n"
        "7. 一百六十字到二百六十字。"
    )
    user = (
        "上周事项：\n"
        + ("\n".join(f"- {item}" for item in last) or "- （无）")
        + "\n\n本周事项：\n"
        + ("\n".join(f"- {item}" for item in now) or "- （无）")
        + "\n\n仍能对上、这周还在推进的上周事项：\n"
        + ("\n".join(f"- {item}" for item in kept) or "- （无）")
        + "\n\n本周新出现、上周没有的事项：\n"
        + ("\n".join(f"- {item}" for item in fresh) or "- （无）")
    )
    raw = ""
    try:
        raw = await client.complete_text(system, user, temperature=0.3, max_tokens=500)
    except Exception:
        raw = ""
    text = collapse_paragraph(raw or "")
    if len(text) < 24:
        text = _fallback_compare(previous=last, current=now, continued=kept, added=fresh)
    return text


def tighten_chapter_spacing(body: str) -> str:
    """一二三章标题上下不留空行，标题紧贴正文。条目之间的空行保留。"""
    text = (body or "").replace("\r\n", "\n")
    text = re.sub(r"\n{2,}(?=[一二三四五六七八九十]+[、.．])", "\n", text)
    text = re.sub(r"(?m)^([一二三四五六七八九十]+[、.．][^\n]*)\n+", r"\1\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def shift_chapter_marks(body: str, by: int = 1) -> str:
    """正文原有「一、」「二、」顺延，给前面的「一、延续」让出序号。"""

    def repl(match: re.Match[str]) -> str:
        idx = _CN.find(match.group(1))
        if idx < 0 or idx + by >= len(_CN):
            return match.group(0)
        return f"{_CN[idx + by]}{match.group(2)}"

    return re.sub(r"(?m)^([一二三四五六七八九])([、.．])", repl, body or "")


def strip_continuation_chapter(body: str) -> str:
    """去掉「延续」章。第一期没有上一周期，不应保留这段。"""
    lines = (body or "").splitlines()
    out: list[str] = []
    skipping = False
    heading = re.compile(r"^[一二三四五六七八九十]+[、.．]\s*(.*)$")
    for line in lines:
        match = heading.match(line.strip())
        if match:
            label = match.group(1)
            skipping = label.startswith("延续") or label.startswith("上周对比")
            if skipping:
                continue
        if skipping:
            continue
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def remember_snapshot(
    cfg: dict[str, Any],
    *,
    period: str,
    items: list[dict[str, Any]],
    source: str = "schedule",
) -> dict[str, Any]:
    snaps = [s for s in (cfg.get("cycle_snapshots") or []) if isinstance(s, dict)]
    snaps.append({"period": period[:80], "items": items[:20], "source": source})
    cfg["cycle_snapshots"] = snaps[-3:]
    return cfg


def urls_of(items: list[dict[str, Any]]) -> list[str]:
    found: list[str] = []
    for item in items:
        for src in item.get("urls") or []:
            url = src.get("url") if isinstance(src, dict) else ""
            if url:
                found.append(url)
    return found
