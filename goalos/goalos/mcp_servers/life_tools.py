#!/usr/bin/env python3
"""生活目标的 MCP 工具。只暴露发现、热点、验链和学习检索，编排仍在 Harness。"""

from __future__ import annotations

import json

from mcp.server.mcpserver import MCPServer

mcp = MCPServer("goalos-life")


@mcp.tool()
async def news_discover(region: str, topics: str, limit: int = 16) -> str:
    """按地域和主题发现可打开的新闻候选。"""
    from goalos.life_goals.article_discover import discover_article_candidates
    from goalos.life_goals.topic_filter import filter_candidates_by_topic

    found = await discover_article_candidates(region, limit=limit, probe=True, topics=topics)
    found = filter_candidates_by_topic(found, topics, limit=limit)
    return json.dumps(
        [{"title": c.title, "url": c.url, "platform": c.platform, "excerpt": c.excerpt} for c in found],
        ensure_ascii=False,
    )


@mcp.tool()
async def news_hot_topics(topics: str, limit: int = 12) -> str:
    """拉取热点标题并按主题过滤。"""
    import httpx

    from goalos.life_goals.article_discover import fetch_weibo_hot_topics
    from goalos.life_goals.link_verify import BROWSER_UA
    from goalos.life_goals.topic_filter import filter_texts_by_topic

    async with httpx.AsyncClient(timeout=4, headers={"User-Agent": BROWSER_UA}, follow_redirects=True) as http:
        hot = await fetch_weibo_hot_topics(http, limit=30)
    return json.dumps(filter_texts_by_topic(hot, topics, limit=limit), ensure_ascii=False)


@mcp.tool()
async def news_verify(events_json: str, region: str = "") -> str:
    """对模型写出的事件做链接探活，返回通过和未通过的条目。"""
    from goalos.life_goals.link_verify import parse_events_from_json, verify_events

    raw = json.loads(events_json or "[]")
    events = parse_events_from_json({"events": raw} if isinstance(raw, list) else raw)
    report = await verify_events(events, region=region or None, timeout=5)
    return json.dumps(
        {"passed": [e.to_dict() for e in report.passed], "failed": report.failed},
        ensure_ascii=False,
    )


@mcp.tool()
async def learn_search(theme: str, subject: str) -> str:
    """检索学习计划可用的公开资料摘录。"""
    from goalos.life_goals.learn_pipeline import gather_plan_evidence_local

    evidence = await gather_plan_evidence_local(theme, subject)
    return json.dumps({"evidence": evidence}, ensure_ascii=False)


if __name__ == "__main__":
    mcp.run(transport="stdio")
