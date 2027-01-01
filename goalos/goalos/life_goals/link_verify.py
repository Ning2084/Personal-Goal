"""链接验真：可访问即可采用；权威白名单优先标注，其它按地方/自媒体标注。"""

from __future__ import annotations

import asyncio
from html import unescape
import logging
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx

from goalos.life_goals.news_sources import match_platform_name

log = logging.getLogger("goalos.news.verify")

# 常见地方新闻域名片段（启发式）
LOCAL_HINTS = (
    "gov.cn",
    "news.",
    "daily",
    "evening",
    "youth.cn",
    "china.com",
    "sina.com",
    "sohu.com",
    "qq.com",
    "163.com",
    "thepaper.cn",
    "jiemian.com",
    "yicai.com",
    "stcn.com",
    "cls.cn",
)


@dataclass
class LinkCheck:
    url: str
    ok: bool
    reason: str = ""
    platform: str | None = None
    source_kind: str = "official"  # official | local | self_media
    final_url: str | None = None
    excerpt: str = ""


@dataclass
class SourceItem:
    """同一方向下的一条检索记录（子标题 + 链接）。"""

    subtitle: str
    platform: str = ""
    url: str = ""
    source_kind: str = "official"

    def display_platform(self) -> str:
        name = (self.platform or "未命名来源").strip()
        if self.source_kind == "self_media":
            if name.startswith("自媒体"):
                return name
            return f"自媒体_{name}"
        return name

    def to_dict(self) -> dict[str, Any]:
        return {
            "subtitle": self.subtitle,
            "platform": self.platform,
            "url": self.url,
            "source_kind": self.source_kind,
        }


@dataclass
class EventDraft:
    """一个方向/议题：综合标题 + 详述；可含多条检索来源。"""

    title: str
    brief: str
    detail: str = ""
    platform: str = ""
    url: str = ""
    source_kind: str = "official"
    sources: list[SourceItem] = field(default_factory=list)

    def ensure_sources(self) -> list[SourceItem]:
        if self.sources:
            return self.sources
        if self.url:
            return [
                SourceItem(
                    subtitle=self.title,
                    platform=self.platform,
                    url=self.url,
                    source_kind=self.source_kind,
                )
            ]
        return []

    def display_platform(self) -> str:
        name = (self.platform or "未命名来源").strip()
        if self.source_kind == "self_media":
            if name.startswith("自媒体"):
                return name
            return f"自媒体_{name}"
        return name

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "brief": self.brief,
            "detail": self.detail,
            "platform": self.platform,
            "url": self.url,
            "source_kind": self.source_kind,
            "sources": [s.to_dict() for s in self.sources],
        }


@dataclass
class VerifyReport:
    passed: list[EventDraft] = field(default_factory=list)
    failed: list[dict[str, Any]] = field(default_factory=list)


def normalize_url(raw: str) -> str:
    return (raw or "").strip().rstrip(".,;，。；]")


def host_allowed(host: str, allow: set[str]) -> bool:
    h = host.lower().removeprefix("www.")
    for d in allow:
        d = d.lower().removeprefix("www.")
        if h == d or h.endswith("." + d):
            return True
    return False


def classify_source(host: str, region: str | None, llm_platform: str) -> tuple[str, str]:
    """返回 (source_kind, platform_display_base)。"""
    official = match_platform_name(host, region)
    if official:
        return "official", official
    h = host.lower()
    if any(x in h for x in LOCAL_HINTS) or h.endswith(".gov.cn"):
        return "local", llm_platform or host
    # 明确自媒体标记
    if llm_platform.startswith("自媒体") or "公众号" in llm_platform or "微博" in llm_platform:
        return "self_media", llm_platform.replace("自媒体_", "").replace("自媒体", "").strip() or host
    return "self_media", llm_platform or host


BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


def article_excerpt(resp: httpx.Response) -> str:
    if "html" not in resp.headers.get("content-type", "").lower():
        return ""
    if "charset=" not in resp.headers.get("content-type", "").lower() and re.search(
        rb"charset=[\"']?(gb2312|gbk|gb18030)", resp.content[:4096], re.I
    ):
        resp.encoding = "gb18030"
    html = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", resp.text[:600000], flags=re.I | re.S)
    paragraphs = re.findall(r"<p\b[^>]*>(.*?)</p>", html, re.S | re.I)
    texts = [re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]*>", "", p))).strip() for p in paragraphs]
    return " ".join(t for t in texts if len(t) >= 30)[:360]


async def check_url(
    url: str,
    *,
    region: str | None,
    client: httpx.AsyncClient,
    llm_platform: str = "",
) -> LinkCheck:
    url = normalize_url(url)
    if not url.startswith("http"):
        return LinkCheck(url=url, ok=False, reason="不是 http(s) 链接")
    try:
        parsed = urlparse(url)
    except Exception:
        return LinkCheck(url=url, ok=False, reason="URL 无法解析")
    host = (parsed.hostname or "").lower()
    if not host:
        return LinkCheck(url=url, ok=False, reason="缺少域名")

    kind, platform = classify_source(host, region, llm_platform)
    try:
        resp = await client.get(url, follow_redirects=True)
        if not resp.is_success:
            # 文章页打不开则直接失败，禁止回退到站点首页（否则交付链接只剩平台页）
            return LinkCheck(
                url=url,
                ok=False,
                reason=f"HTTP {resp.status_code}",
                platform=platform,
                source_kind=kind,
            )
        final = str(resp.url) if resp.url else url
        return LinkCheck(
            url=url,
            ok=True,
            reason="ok",
            platform=platform,
            source_kind=kind,
            final_url=final,
            excerpt=article_excerpt(resp),
        )
    except httpx.TimeoutException:
        return LinkCheck(url=url, ok=False, reason="请求超时", platform=platform, source_kind=kind)
    except Exception as exc:  # noqa: BLE001
        return LinkCheck(url=url, ok=False, reason=f"请求失败：{exc}", platform=platform, source_kind=kind)


def _norm_kind(raw: str) -> str:
    sk = (raw or "official").strip()
    return sk if sk in ("official", "local", "self_media") else "official"


def parse_events_from_json(data: dict[str, Any]) -> list[EventDraft]:
    events: list[EventDraft] = []
    raw_events = data.get("events") or []
    if not isinstance(raw_events, list):
        return events
    for item in raw_events:
        if not isinstance(item, dict):
            continue
        sk = _norm_kind(str(item.get("source_kind") or "official"))
        sources: list[SourceItem] = []
        raw_sources = item.get("sources") or item.get("items") or []
        if isinstance(raw_sources, list):
            for s in raw_sources:
                if not isinstance(s, dict):
                    continue
                sub = str(s.get("subtitle") or s.get("title") or "").strip()
                url = normalize_url(str(s.get("url") or ""))
                if not sub and not url:
                    continue
                sources.append(
                    SourceItem(
                        subtitle=sub or str(item.get("title") or "").strip(),
                        platform=str(s.get("platform") or "").strip(),
                        url=url,
                        source_kind=_norm_kind(str(s.get("source_kind") or sk)),
                    )
                )
        url = normalize_url(str(item.get("url") or ""))
        platform = str(item.get("platform") or "").strip()
        if not sources and url:
            sources = [
                SourceItem(
                    subtitle=str(item.get("title") or "").strip(),
                    platform=platform,
                    url=url,
                    source_kind=sk,
                )
            ]
        if sources and not url:
            url = sources[0].url
            platform = platform or sources[0].platform
            sk = sources[0].source_kind
        events.append(
            EventDraft(
                title=str(item.get("title") or "").strip(),
                brief=str(item.get("brief") or "").strip(),
                detail=str(item.get("detail") or "").strip(),
                platform=platform,
                url=url,
                source_kind=sk,
                sources=sources,
            )
        )
    return events


async def verify_events(
    events: list[EventDraft],
    *,
    region: str | None,
    timeout: float = 12.0,
) -> VerifyReport:
    report = VerifyReport()
    if not events:
        return report
    from goalos.life_goals.article_discover import is_hub_or_home_url

    async with httpx.AsyncClient(
        timeout=timeout,
        headers={"User-Agent": BROWSER_UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"},
        follow_redirects=True,
    ) as client:
        # Fetch each URL once, with bounded concurrency. Assemble the report in input order.
        urls = {}
        for ev in events:
            if ev.title and ev.brief and ev.detail:
                for src in ev.ensure_sources():
                    if src.url:
                        urls.setdefault(src.url, src.platform or ev.platform)
        slots = asyncio.Semaphore(4)

        async def probe(url, platform):
            async with slots:
                return await check_url(url, region=region, client=client, llm_platform=platform)

        results = await asyncio.gather(*(probe(url, platform) for url, platform in urls.items()))
        checks = dict(zip(urls, results))
        for ev in events:
            if not ev.title or not ev.brief:
                report.failed.append({"event": ev.to_dict(), "reason": "缺少标题或列表简述"})
                continue
            if not ev.detail:
                report.failed.append({"event": ev.to_dict(), "reason": "缺少详述分析"})
                continue
            srcs = list(ev.ensure_sources())
            if not srcs:
                report.failed.append({"event": ev.to_dict(), "reason": "缺少新闻链接"})
                continue
            ok_sources: list[SourceItem] = []
            fail_reasons: list[str] = []
            for src in srcs:
                if not src.url:
                    fail_reasons.append("缺少链接")
                    continue
                check = checks[src.url]
                if not check.ok:
                    fail_reasons.append(check.reason or "验链失败")
                    continue
                final = check.final_url or src.url
                if is_hub_or_home_url(final):
                    fail_reasons.append("链接仅为平台首页或栏目页")
                    continue
                if check.platform:
                    src.platform = check.platform
                if check.source_kind:
                    src.source_kind = check.source_kind
                src.url = final
                ok_sources.append(src)
            if not ok_sources:
                report.failed.append(
                    {
                        "event": ev.to_dict(),
                        "reason": "；".join(fail_reasons[:3]) or "来源验链全部失败",
                    }
                )
                continue
            ev.sources = ok_sources
            ev.url = ok_sources[0].url
            ev.platform = ok_sources[0].platform or ev.platform
            ev.source_kind = ok_sources[0].source_kind
            report.passed.append(ev)
    return report
