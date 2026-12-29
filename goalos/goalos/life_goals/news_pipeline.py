"""新闻报道流水线：主题定向发现 → 多源成簇 → 验链 → 排版。"""

from __future__ import annotations

import json
import logging
from collections import Counter
from typing import Any
from urllib.parse import urlparse

import httpx

from goalos.db.models import GoalRow
from goalos.life_goals.article_discover import (
    ArticleCandidate,
    discover_article_candidates,
    fetch_weibo_hot_topics,
    format_candidates_for_prompt,
    format_hot_topics_for_prompt,
    is_hub_or_home_url,
)
from goalos.life_goals.link_verify import (
    BROWSER_UA,
    EventDraft,
    SourceItem,
    VerifyReport,
    parse_events_from_json,
    verify_events,
)
from goalos.life_goals.news_sources import platform_hint_text
from goalos.life_goals.topic_filter import (
    filter_candidates_by_topic,
    filter_texts_by_topic,
    is_empty_placeholder,
    is_substantive_topic_event,
    scrub_uncertain_sentences,
    topic_keywords,
)
from goalos.llm.deepseek import DeepSeekClient

log = logging.getLogger("goalos.news.pipeline")

MAX_ROUNDS = 3

SYSTEM_RULES = """你是 GoalOS「新闻报道」编辑，读者是普通公民。

必须遵守：
1. 只输出一个 JSON 对象，不要 Markdown，不要代码围栏，不要星号。
2. 简体中文。禁止公文腔与空话。
3. 【主题铁律】每条事件必须直接属于用户「关注主题」中的真实新闻。
   禁止把无关新闻硬拗进主题；也禁止输出「本周无新增/检索无关/暂无信息」这类占位条目。
4. 若提示里已给出「已抓取且与主题相关」的文章页，必须从中选用并写成 3～5 个方向，不得声称没有信息。
5. 【成簇】同一方向多条检索合成一条 event：一个综合 title；sources 含 2～4 条子记录。
   每条子标题必须与该方向 title 同一议题（同一会议/同一政策/同一灾情提示等），
   禁止把仅同属大主题、议题不同的文章塞进同一条（例如寒潮风险提示下挂高产技术特写）。
6. 【来源多样】须同时有官方/央媒与社会媒体；禁止单平台包圆。
7. url 必须是具体文章页，从候选列表原样复制。
8. detail 只写已掌握的公开信息，尽量覆盖：事情经过 → 面临问题 → 已采取措施 → 已披露成效/数据
   → 相关法规政策或呼吁 → 结合已有事实的简要研判（可写，但须有据）。
   【禁止不确定表述】不得出现：尚无公开结果、尚不清楚、不知道、不明白、暂无信息、
   有待观察、目前尚无、成效尚无、查处结果尚无 等说法。没有更多数据时，就写清已披露的事实与措施，不要用「尚无」收尾。
9. JSON：
{
  "events": [
    {
      "title": "综合方向标题",
      "brief": "一句话事实",
      "detail": "公民向综合论述",
      "sources": [
        {
          "subtitle": "单条检索标题",
          "platform": "平台中文名",
          "source_kind": "official 或 local 或 self_media",
          "url": "https://具体文章页"
        }
      ]
    }
  ]
}
10. 不要输出 summary/overview。禁止空 events 时编造一条「无关说明」。
"""


def _prefs(goal: GoalRow) -> dict[str, Any]:
    cfg = goal.life_config or {}
    prefs = cfg.get("preferences") or {}
    return prefs if isinstance(prefs, dict) else {}


def _region(prefs: dict[str, Any]) -> str:
    return str(prefs.get("region") or "中国").strip() or "中国"


def _language(prefs: dict[str, Any]) -> str:
    return str(prefs.get("language") or "中文").strip() or "中文"


def _topics(prefs: dict[str, Any], description: str) -> str:
    t = prefs.get("topics")
    if isinstance(t, list) and t:
        return "、".join(str(x) for x in t if x and x != "其他")
    if isinstance(t, str) and t.strip():
        return t.strip()
    return description[:200] or "综合"


def format_news_body(*, events: list[EventDraft]) -> str:
    parts: list[str] = []
    parts.append("一、事件列表")
    if not events:
        parts.append("本期暂无通过核验的可用来源条目。")
    else:
        for i, ev in enumerate(events, 1):
            parts.append(f"{i}. {ev.title}")
    parts.append("二、事件详述")
    if events:
        for i, ev in enumerate(events, 1):
            parts.append(f"{i}. {ev.title}")
            parts.append(ev.detail)
            grouped: list[tuple[str, list[str]]] = []
            for src in ev.ensure_sources():
                platform = src.display_platform()
                url = (src.url or "").strip()
                if grouped and grouped[-1][0] == platform:
                    if url and url not in grouped[-1][1]:
                        grouped[-1][1].append(url)
                else:
                    grouped.append((platform, [url] if url else []))
            for platform, urls in grouped:
                parts.append(f"来源：{platform}。")
                for url in urls:
                    parts.append(f"链接：{url}")
            parts.append("")
    return "\n".join(parts).strip()


def _list_summary(events: list[EventDraft], topics: str) -> str:
    if not events:
        return f"本期「{topics}」暂无通过核验的报道条目。"
    titles = "；".join(ev.title for ev in events[:4])
    return f"本期关注{topics}，共 {len(events)} 条：{titles}"


async def _generate_json(client: DeepSeekClient, *, user_prompt: str) -> dict[str, Any]:
    return await client.complete_json(
        SYSTEM_RULES,
        user_prompt,
        temperature=0.3,
        max_tokens=5096,
    )


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower().removeprefix("www.")
    except Exception:
        return ""


def _platform_diversity_ok(events: list[EventDraft]) -> bool:
    hosts: list[str] = []
    for ev in events:
        for s in ev.ensure_sources():
            h = _host(s.url)
            if h:
                hosts.append(h.split(".")[0] if h.count(".") >= 1 else h)
    if len(hosts) < 2:
        return True
    counts = Counter(hosts)
    top = counts.most_common(1)[0][1]
    return top < len(hosts)


def _filter_events_by_topic(events: list[EventDraft], topics: str) -> list[EventDraft]:
    kept: list[EventDraft] = []
    for ev in events:
        blob = f"{ev.title} {ev.brief} {ev.detail}" + "".join(
            f" {s.subtitle}" for s in ev.ensure_sources()
        )
        if is_empty_placeholder(blob):
            continue
        if is_substantive_topic_event(ev.title, ev.brief, ev.detail, topics):
            kept.append(ev)
    return kept


# 用于「事件标题 ↔ 子来源」对齐的焦点词（优先长词）
_FOCUS_EXTRA = (
    "中央农村工作会议",
    "农村工作会议",
    "低温寒冻害",
    "寒冻害",
    "风险提示",
    "智慧农业",
    "科技特派员",
    "有奖征集",
    "质量安全",
    "农药兽药",
    "兽药",
    "农药",
    "寒潮",
    "低温",
    "冻害",
    "冬小麦",
    "设施农业",
    "粮食产量",
    "十一连丰",
    "稳产增产",
    "保供",
    "房价",
    "楼市",
    "房贷",
    "二手房",
)


def _event_focus_tokens(title: str, topics: str) -> list[str]:
    """从事件标题提取议题焦点词，用于剔除同主题但不同事件的子链接。"""
    t = title or ""
    pool = list(_FOCUS_EXTRA) + list(topic_keywords(topics))
    hits = [k for k in sorted(set(pool), key=len, reverse=True) if k and k in t]
    # 去被更长词包含的短词，保留信息密度
    filtered: list[str] = []
    for k in hits:
        if any(k != longer and k in longer for longer in filtered):
            continue
        filtered.append(k)
    return filtered[:12]


def _source_fits_event(subtitle: str, event_title: str, topics: str) -> bool:
    sub = (subtitle or "").strip()
    if not sub:
        return False
    focus = _event_focus_tokens(event_title, topics)
    if not focus:
        # 无焦点词时：至少要求与主题相关，且与标题有 2 字以上重叠片段
        if not is_substantive_topic_event(sub, "", "", topics):
            return False
        for n in (4, 3, 2):
            for i in range(0, max(0, len(event_title) - n + 1)):
                frag = event_title[i : i + n]
                if frag.strip() and frag in sub:
                    return True
        return False
    return any(k in sub for k in focus)


def _prune_sources_to_event(ev: EventDraft, topics: str) -> EventDraft:
    srcs = list(ev.ensure_sources())
    if not srcs:
        return ev
    fitted = [s for s in srcs if _source_fits_event(s.subtitle or s.url, ev.title, topics)]
    if fitted:
        ev.sources = fitted
        ev.url = fitted[0].url
        ev.platform = fitted[0].platform or ev.platform
    else:
        # 子来源均与本方向议题不符：清空，避免挂载无关稿
        ev.sources = []
        ev.url = ""
    return ev


def _pick_candidate_for_event(
    cands: list[ArticleCandidate], event_title: str, topics: str, *, used: set[str]
) -> ArticleCandidate | None:
    ranked = [
        c
        for c in cands
        if c.url not in used and _source_fits_event(c.title, event_title, topics)
    ]
    if ranked:
        return ranked[0]
    # 议题对齐失败时退回主题相关且未用过的候选
    for c in cands:
        if c.url not in used:
            return c
    return None


def _polish_events(events: list[EventDraft], topics: str) -> list[EventDraft]:
    """去掉不确定表述，并按事件标题剔除无关子来源。"""
    out: list[EventDraft] = []
    for ev in events:
        ev.detail = scrub_uncertain_sentences(ev.detail)
        if ev.brief:
            ev.brief = scrub_uncertain_sentences(ev.brief) or ev.brief
        ev = _prune_sources_to_event(ev, topics)
        if not ev.sources and not ev.url:
            continue
        if is_empty_placeholder(f"{ev.title} {ev.brief} {ev.detail}"):
            continue
        if not is_substantive_topic_event(ev.title, ev.brief, ev.detail, topics):
            continue
        out.append(ev)
    return out


def _base_user_prompt(
    goal: GoalRow,
    prefs: dict[str, Any],
    *,
    window_label: str | None = None,
    day_span: str | None = None,
    article_cands: list[ArticleCandidate] | None = None,
    hot_topics: list[str] | None = None,
) -> str:
    region = _region(prefs)
    language = _language(prefs)
    topics = _topics(prefs, goal.description or "")
    cadence = (goal.life_config or {}).get("cadence") or prefs.get("cadence") or "weekly"
    from goalos.services.cadence import cadence_label_zh

    cadence_zh = cadence_label_zh(str(cadence))
    range_block = ""
    if window_label or day_span:
        range_block = (
            f"叙述时间参考：{window_label or day_span}（日历：{day_span or window_label}）\n"
            "时间窗仅作背景；必须依据下方「已抓取且与主题相关」的文章页写成报道，"
            "不得因窗口偏短就输出「无新增信息」占位条。\n"
        )
    n = len(article_cands or [])
    cand_block = format_candidates_for_prompt(article_cands or [])
    hot_block = format_hot_topics_for_prompt(hot_topics or [])
    must_write = (
        f"已提供 {n} 条与「{topics}」相关的可打开文章页，请据此写出至少 3 个方向的 events；"
        "严禁输出「检索无关/无新增公开信息」之类条目。"
        if n
        else f"当前主题相关候选较少，仍须围绕「{topics}」撰写；禁止写无关领域，禁止空占位条目。"
    )
    return (
        f"任务标题：{goal.title}\n"
        f"关注主题（必须覆盖，可分多条方向分别写）：{topics}\n"
        f"地域：{region}\n"
        f"内容语言：{language}\n"
        f"推送周期：{cadence_zh}\n"
        f"{range_block}"
        f"平台与来源要求：\n{platform_hint_text(region)}\n"
        f"{hot_block}\n"
        f"{cand_block}\n"
        f"{must_write}\n"
        "同一方向多条检索合成一条（综合 title + sources 多子标题）；"
        "每条子标题必须与该方向同一议题；官方/央媒与社会媒体都要有；不要单平台包圆。\n"
        "detail 只陈述已披露事实、问题、措施、成效与有据研判；禁止「尚无公开结果」等不确定收尾。"
    )


def _bind_to_candidates(
    events: list[EventDraft], cands: list[ArticleCandidate], topics: str
) -> list[EventDraft]:
    """仅用主题相关候选纠正空链/首页；优先绑与事件标题同议题的候选。"""
    if not cands:
        return events
    cand_urls = {c.url for c in cands}
    used: set[str] = set()
    for ev in events:
        if is_empty_placeholder(f"{ev.title} {ev.brief} {ev.detail}"):
            continue
        srcs = list(ev.ensure_sources()) or [
            SourceItem(subtitle=ev.title, platform=ev.platform, url=ev.url, source_kind=ev.source_kind)
        ]
        fixed: list[SourceItem] = []
        for src in srcs:
            if src.url in cand_urls and not is_hub_or_home_url(src.url):
                # 候选内但仍与事件议题不符：丢弃，另选同议题
                if src.subtitle and not _source_fits_event(src.subtitle, ev.title, topics):
                    pick = _pick_candidate_for_event(cands, ev.title, topics, used=used)
                    if pick:
                        used.add(pick.url)
                        fixed.append(
                            SourceItem(
                                subtitle=pick.title,
                                platform=pick.platform,
                                url=pick.url,
                                source_kind=src.source_kind,
                            )
                        )
                    continue
                used.add(src.url)
                fixed.append(src)
                continue
            if not src.url or is_hub_or_home_url(src.url):
                pick = _pick_candidate_for_event(cands, ev.title, topics, used=used)
                if not pick:
                    continue
                used.add(pick.url)
                fixed.append(
                    SourceItem(
                        subtitle=src.subtitle or pick.title,
                        platform=src.platform or pick.platform,
                        url=pick.url,
                        source_kind=src.source_kind,
                    )
                )
            else:
                # 非候选但像文章页：保留，交给验链与后续议题过滤
                fixed.append(src)
        ev.sources = fixed
        if fixed:
            ev.url = fixed[0].url
            ev.platform = fixed[0].platform or ev.platform
    return events


def _bootstrap_events_from_candidates(
    cands: list[ArticleCandidate],
    topics: str,
    *,
    max_groups: int = 4,
) -> list[EventDraft]:
    """候选充足但模型仍空转时：按主题关键词粗分组成簇，保证有可验真内容。"""
    if len(cands) < 2:
        return []
    # 简单按平台交错取 2～3 条一组
    groups: list[list[ArticleCandidate]] = []
    bucket: list[ArticleCandidate] = []
    seen_host: set[str] = set()
    for c in cands:
        h = _host(c.url)
        bucket.append(c)
        if h:
            seen_host.add(h)
        if len(bucket) >= 2 and (len(seen_host) >= 2 or len(bucket) >= 3):
            groups.append(bucket)
            bucket = []
            seen_host = set()
        if len(groups) >= max_groups:
            break
    if bucket and len(bucket) >= 2:
        groups.append(bucket)
    out: list[EventDraft] = []
    for g in groups:
        title = g[0].title[:40] or topics
        sources = [
            SourceItem(subtitle=x.title[:80], platform=x.platform, url=x.url, source_kind="official")
            for x in g
        ]
        detail = (
            f"围绕「{topics}」已披露报道：{'；'.join(x.title[:30] for x in g)}。"
            "上述来源分别说明相关进展、对居民生活的影响以及已公布的措施与数据。"
        )
        out.append(
            EventDraft(
                title=title,
                brief=title,
                detail=detail,
                platform=sources[0].platform,
                url=sources[0].url,
                sources=sources,
            )
        )
    return out


async def run_news_pipeline(
    goal: GoalRow,
    client: DeepSeekClient,
    *,
    window_label: str | None = None,
    day_span: str | None = None,
) -> tuple[str, str, dict[str, Any]]:
    prefs = _prefs(goal)
    region = _region(prefs)
    topics = _topics(prefs, goal.description or "")
    kept: list[EventDraft] = []
    last_failed: list[dict[str, Any]] = []
    rounds_done = 0

    raw_cands = await discover_article_candidates(
        region, limit=56, probe=True, topics=topics
    )
    article_cands = filter_candidates_by_topic(raw_cands, topics, limit=40)

    hot_topics: list[str] = []
    async with httpx.AsyncClient(
        timeout=12.0,
        headers={
            "User-Agent": BROWSER_UA,
            "Accept": "text/html,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
        },
        follow_redirects=True,
    ) as http:
        all_hot = await fetch_weibo_hot_topics(http, limit=30)
        hot_topics = filter_texts_by_topic(all_hot, topics, limit=12)

    log.info(
        "news_pipeline goal=%s topics=%s on_topic_cands=%s/%s weibo_hot=%s",
        goal.id,
        topics,
        len(article_cands),
        len(raw_cands),
        len(hot_topics),
    )

    for round_idx in range(1, MAX_ROUNDS + 1):
        rounds_done = round_idx
        base = _base_user_prompt(
            goal,
            prefs,
            window_label=window_label,
            day_span=day_span,
            article_cands=article_cands,
            hot_topics=hot_topics,
        )
        if round_idx == 1:
            user = base
        else:
            extra = ""
            if kept and not _platform_diversity_ok(kept):
                extra = "\n【纠正】上一轮来源过于单一，本轮必须换用不同平台。\n"
            if not kept:
                extra += "\n【纠正】禁止再写「无新增/无关」占位；必须从候选文章页产出真实方向。\n"
            user = (
                base
                + extra
                + "\n\n--- 已通过验链（保留）---\n"
                + json.dumps([e.to_dict() for e in kept], ensure_ascii=False, indent=2)
                + "\n\n--- 未通过 --- \n"
                + json.dumps(last_failed, ensure_ascii=False, indent=2)
                + "\n输出完整 events JSON。"
            )

        log.info("news_pipeline goal=%s round=%s", goal.id, round_idx)
        data = await _generate_json(client, user_prompt=user)
        events = _polish_events(_filter_events_by_topic(parse_events_from_json(data), topics), topics)
        if article_cands:
            events = _bind_to_candidates(events, article_cands, topics)
            events = _polish_events(events, topics)
        report: VerifyReport = await verify_events(events, region=region)
        by_title = {e.title: e for e in kept}
        for e in report.passed:
            by_title[e.title] = e
        kept = _polish_events(_filter_events_by_topic(list(by_title.values()), topics), topics)
        last_failed = report.failed
        if kept and (not last_failed or round_idx >= 2):
            if _platform_diversity_ok(kept) or round_idx >= 2:
                break
        log.info(
            "news_pipeline goal=%s round=%s failed=%s passed=%s",
            goal.id,
            round_idx,
            len(last_failed),
            len(kept),
        )

    if not kept and article_cands:
        log.warning("news_pipeline goal=%s llm empty; fallback prompt", goal.id)
        fallback_prompt = (
            _base_user_prompt(
                goal,
                prefs,
                window_label=window_label,
                day_span=day_span,
                article_cands=article_cands,
                hot_topics=hot_topics,
            )
            + "\n\n【强制】必须从下列主题相关文章页生成至少 3 个方向；"
            "严禁「无信息」占位与「尚无公开结果」收尾；每方向 sources≥2 且同议题：\n"
            + format_candidates_for_prompt(article_cands, max_n=16)
        )
        rounds_done += 1
        data = await _generate_json(client, user_prompt=fallback_prompt)
        events = _polish_events(_filter_events_by_topic(parse_events_from_json(data), topics), topics)
        events = _bind_to_candidates(events, article_cands, topics)
        events = _polish_events(events, topics)
        report = await verify_events(events, region=region)
        kept = _polish_events(_filter_events_by_topic(list(report.passed), topics), topics)
        last_failed = report.failed

    # 模型仍空：用主题候选直接成簇，避免「假无新闻」带无关链
    if not kept and len(article_cands) >= 2:
        log.warning("news_pipeline goal=%s bootstrap from on-topic candidates", goal.id)
        boot = _bootstrap_events_from_candidates(article_cands, topics)
        report = await verify_events(boot, region=region)
        kept = _polish_events(_filter_events_by_topic(list(report.passed), topics), topics)
        last_failed = report.failed

    kept = _polish_events(_filter_events_by_topic(kept, topics), topics)

    summary = _list_summary(kept, topics)
    body = format_news_body(events=kept)
    meta = {
        "pipeline": "topic_cluster_verify",
        "rounds": rounds_done,
        "passed": len(kept),
        "failed_last_round": len(last_failed),
        "failed_reasons": [f.get("reason") for f in last_failed[:8]],
        "article_candidates": len(article_cands),
        "raw_candidates": len(raw_cands),
        "weibo_hot_on_topic": len(hot_topics),
        "topics": topics,
        "platform_diversity": _platform_diversity_ok(kept),
        "region": region,
        "failed_hidden": True,
        "window_label": window_label,
        "day_span": day_span,
        "items": [
            {
                "title": ev.title,
                "urls": [
                    {"url": src.url, "platform": src.display_platform(), "subtitle": src.subtitle}
                    for src in ev.ensure_sources()
                    if src.url
                ],
            }
            for ev in kept
        ],
    }
    return summary[:160], body, meta
