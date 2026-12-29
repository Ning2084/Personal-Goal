"""影视 / 小说 / 旅游 / 饭馆：按任务偏好生成一期收件箱正文。"""

from __future__ import annotations

import logging
from typing import Any

from goalos.db.models import GoalRow
from goalos.life_goals.catalog import get_profile
from goalos.llm.deepseek import DeepSeekClient

log = logging.getLogger("goalos.reco.pipeline")

RECO_KINDS = frozenset({"media_reco", "novel_reco", "trip_plan", "dining_reco"})

_KIND_SHAPE = {
    "media_reco": (
        "输出两轨：大众热点、小众有看点。每条含片名、类型、适合心情、推荐理由；禁止剧透关键转折。"
        "不要写未上映日期或票房精确数字，除非你能用「公开口碑」这类概括。"
    ),
    "novel_reco": (
        "只推荐书目：书名、作者、题材、篇幅感、适合谁读、推荐理由。禁止输出小说正文或章节。"
    ),
    "trip_plan": (
        "按出发城市、抵达城市，以及精确到小时的出发时间和返程时间安排。"
        "给出至少两种出行方式对比、一份按天的行程、酒店参考档位。"
        "价格一律写成区间并标明「参考」，不要编造订单号、车次余票或已锁定报价。"
    ),
    "dining_reco": (
        "给出两套方案：性价比、味道优先。每套含店名或类型、人均区间、距离或通勤、为什么适合这顿饭。"
        "味道优先的人均不超过性价比方案的 3 倍。不要写「全网第一」。"
    ),
}


def _prefs(goal: GoalRow) -> dict[str, Any]:
    cfg = goal.life_config or {}
    prefs = cfg.get("preferences") or {}
    return prefs if isinstance(prefs, dict) else {}


def _positive_int(raw: Any, *, limit: int = 20) -> int | None:
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return None
    if n < 1:
        return None
    return min(n, limit)


def reco_quota_line(kind: str, prefs: dict[str, Any]) -> str:
    """有推荐数量时，要求本期条数与填写一致。未填则不限定。"""
    count = _positive_int(prefs.get("reco_count"))
    if kind == "media_reco" and count is None:
        hot = _positive_int(prefs.get("hot_count"))
        niche = _positive_int(prefs.get("niche_count"))
        if hot or niche:
            return f"大众热点正好 {hot or 1} 部，小众有看点正好 {niche or 1} 部。"
    if count is None:
        return ""
    if kind == "media_reco":
        return f"本期推荐合计正好 {count} 部。热点与小众都要有，两边条数相加等于 {count}，不要多也不要少。"
    if kind == "novel_reco":
        return f"本期正好推荐 {count} 本，不要多也不要少。"
    return ""


def _format_body(data: dict[str, Any]) -> tuple[str, str]:
    summary = str(data.get("summary") or "").strip()
    sections = data.get("sections") if isinstance(data.get("sections"), list) else []
    lines: list[str] = ["一、本期清单", ""]
    names: list[str] = []
    for sec in sections:
        if not isinstance(sec, dict):
            continue
        for item in sec.get("items") or []:
            if isinstance(item, dict) and item.get("name"):
                names.append(str(item["name"]).strip())
    if not names:
        names = [str(s.get("title")).strip() for s in sections if isinstance(s, dict) and s.get("title")]
    for i, name in enumerate(names, 1):
        lines.append(f"{i}. {name}")
    lines.extend(["", "二、详述", ""])
    for i, sec in enumerate(sections, 1):
        if not isinstance(sec, dict):
            continue
        title = str(sec.get("title") or f"部分{i}").strip()
        detail = str(sec.get("detail") or "").strip()
        lines.append(f"{i}. {title}")
        if detail:
            lines.append(detail)
        for j, item in enumerate(sec.get("items") or [], 1):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            why = str(item.get("why") or "").strip()
            note = str(item.get("note") or "").strip()
            if name:
                lines.append(f"（{j}）{name}")
            if why:
                lines.append(why)
            if note:
                lines.append(note)
        lines.append("")
    body = "\n".join(lines).strip()
    if not summary:
        summary = "；".join(names[:3]) or "本期推荐已生成"
    return summary[:160], body


async def run_reco_pipeline(
    goal: GoalRow,
    client: DeepSeekClient,
    *,
    window_label: str | None = None,
    day_span: str | None = None,
) -> tuple[str, str, dict[str, Any]]:
    kind = goal.kind or "media_reco"
    profile = get_profile(kind)
    prefs = _prefs(goal)
    shape = _KIND_SHAPE.get(kind, "按任务描述给出可执行建议。")
    quota = reco_quota_line(kind, prefs)
    system = (
        f"你是 GoalOS「{profile.title_zh}」编辑。\n"
        f"语气：{profile.tone_prompt}\n"
        "只输出一个 JSON 对象，不要 Markdown 围栏。\n"
        "简体中文。禁止「尚无」「不清楚」「不知道」等空转表述；写已整理好的参考内容。\n"
        f"{shape}\n"
        + (f"{quota}\n" if quota else "")
        + "JSON 结构：\n"
        '{"summary":"一句话","sections":[{"title":"分轨标题","detail":"总述",'
        '"items":[{"name":"名称","why":"理由","note":"补充"}]}]}'
    )
    user = (
        f"任务标题：{goal.title}\n"
        f"任务描述：{(goal.description or '')[:1200]}\n"
        f"用户偏好：{prefs}\n"
        f"时间参考：{window_label or day_span or '本期'}\n"
        "请生成本期可直接放进收件箱的内容。"
    )
    data = await client.complete_json(system, user, temperature=0.4, max_tokens=4096)
    payload = data if isinstance(data, dict) else {}
    summary, body = _format_body(payload)
    items: list[dict[str, Any]] = []
    for section in payload.get("sections") or []:
        if not isinstance(section, dict):
            continue
        for item in section.get("items") or []:
            if isinstance(item, dict) and str(item.get("name") or "").strip():
                items.append({"title": str(item.get("name")).strip()[:180], "urls": []})
    meta = {
        "pipeline": "reco",
        "kind": kind,
        "window_label": window_label,
        "day_span": day_span,
        "sections": len(payload.get("sections") or []),
        "items": items[:20],
    }
    log.info("reco_pipeline goal=%s kind=%s sections=%s", goal.id, kind, meta["sections"])
    return summary, body, meta
