"""生活流水线经 MCP 调用工具。MCP 不可用时退回进程内实现，避免编排和工具互相调用。"""

from __future__ import annotations

import json
import logging
from typing import Any

from goalos.config import settings
from goalos.life_goals.article_discover import ArticleCandidate

log = logging.getLogger("goalos.tools")


def _parse(result: dict[str, Any]) -> Any:
    if not result.get("ok"):
        raise RuntimeError(result.get("error") or "MCP 调用失败")
    data = result.get("data") or {}
    if data.get("isError"):
        raise RuntimeError(" ".join(str(x) for x in (data.get("content") or []))[:300])
    texts = data.get("content") or []
    raw = texts[0] if texts else ""
    if not raw:
        return None
    return json.loads(raw)


async def _call(name: str, arguments: dict[str, Any]) -> Any | None:
    if not settings.mcp_enabled:
        return None
    from goalos.governance.mcp_gateway import mcp_gateway
    from goalos.governance.registry import default_registry

    if not mcp_gateway._tools:
        await mcp_gateway.discover_and_register(default_registry())
    tool = f"mcp.{name}"
    if tool not in mcp_gateway._tools:
        return None
    parsed = _parse(await mcp_gateway.call(tool, arguments))
    return parsed


async def discover_articles(region: str, topics: str, *, limit: int = 16) -> list[ArticleCandidate] | None:
    try:
        payload = await _call("news_discover", {"region": region, "topics": topics, "limit": limit})
    except Exception:
        log.warning("MCP news_discover 失败，改走进程内发现", exc_info=True)
        return None
    if not isinstance(payload, list):
        return None
    rows = []
    for item in payload:
        if isinstance(item, dict) and item.get("url"):
            rows.append(ArticleCandidate(
                title=str(item.get("title") or ""),
                url=str(item["url"]),
                platform=str(item.get("platform") or ""),
                excerpt=str(item.get("excerpt") or ""),
            ))
    return rows


async def hot_topics(topics: str, *, limit: int = 12) -> list[str] | None:
    try:
        payload = await _call("news_hot_topics", {"topics": topics, "limit": limit})
    except Exception:
        log.warning("MCP news_hot_topics 失败，改走进程内热点", exc_info=True)
        return None
    if not isinstance(payload, list):
        return None
    return [str(x) for x in payload if str(x).strip()]


async def verify_news(events: list, region: str):
    """返回 (passed_events, failed)。MCP 未就绪时返回 None，由调用方本地验链。"""
    from goalos.life_goals.link_verify import parse_events_from_json

    try:
        payload = await _call("news_verify", {
            "events_json": json.dumps([e.to_dict() for e in events], ensure_ascii=False),
            "region": region,
        })
    except Exception:
        log.warning("MCP news_verify 失败，改走进程内验链", exc_info=True)
        return None
    if not isinstance(payload, dict):
        return None
    passed = parse_events_from_json({"events": payload.get("passed") or []})
    failed = payload.get("failed") if isinstance(payload.get("failed"), list) else []
    return passed, failed


async def learn_evidence(theme: str, subject: str) -> str | None:
    try:
        payload = await _call("learn_search", {"theme": theme, "subject": subject})
    except Exception:
        log.warning("MCP learn_search 失败，改走进程内检索", exc_info=True)
        return None
    if isinstance(payload, dict):
        return str(payload.get("evidence") or "")
    return None
