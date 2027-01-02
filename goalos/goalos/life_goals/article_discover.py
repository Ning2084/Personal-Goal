"""从权威栏目/社会热点列表页抓取可打开的文章页链接，供新闻出刊选用。"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx

from goalos.life_goals.link_verify import BROWSER_UA, check_url, normalize_url
from goalos.life_goals.news_sources import match_platform_name, seed_hubs_for_region

log = logging.getLogger("goalos.news.discover")

# 社会热点优先，官方通报为辅 —— 避免整期只来自政府网
SEED_LISTING_URLS: dict[str, tuple[tuple[str, str], ...]] = {
    "中国": (
        # 社会媒体
        ("澎湃新闻", "https://www.thepaper.cn/"),
        ("新浪新闻", "https://news.sina.com.cn/"),
        ("网易新闻", "https://news.163.com/"),
        ("腾讯新闻", "https://news.qq.com/"),
        ("界面新闻", "https://www.jiemian.com/"),
        ("中国新闻网", "https://www.chinanews.com.cn/"),
        # 央媒 / 官方（粮食/农业相关列表优先）
        ("农业农村部新闻", "https://www.moa.gov.cn/xw/"),
        ("农业农村部最新发布", "https://www.moa.gov.cn/xw/zxfb/"),
        ("新华网时政", "https://www.news.cn/politics/"),
        ("人民网时政", "http://politics.people.com.cn/"),
        ("央视网新闻", "https://news.cctv.com/"),
        ("中国政府网要闻", "https://www.gov.cn/yaowen/liebiao/"),
        ("国家发改委新闻发布", "https://www.ndrc.gov.cn/xwdt/xwfb/"),
        ("国家统计局要闻", "https://www.stats.gov.cn/xw/szyw/"),
    ),
}

WEIBO_HOT_URL = "https://s.weibo.com/top/summary?cate=realtimehot"

_HREF_RE = re.compile(
    r"""<a\b[^>]*href\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a>""",
    re.I | re.S,
)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_WEIBO_HOT_RE = re.compile(
    r"""<a[^>]+href=["']([^"']*weibo\.com/[^"']+)["'][^>]*>(.*?)</a>""",
    re.I | re.S,
)
_WEIBO_TEXT_RE = re.compile(
    r"""td-02[^>]*>\s*<a[^>]*>(.*?)</a>""",
    re.I | re.S,
)


@dataclass(frozen=True)
class ArticleCandidate:
    title: str
    url: str
    platform: str
    excerpt: str = ""


def looks_like_article_url(url: str) -> bool:
    """具体新闻/公告页：含年月目录、content_/t20 文号，或深层文章路径。"""
    try:
        p = urlparse(normalize_url(url))
    except Exception:
        return False
    if p.scheme not in ("http", "https"):
        return False
    path = (p.path or "").lower()
    if path in ("", "/"):
        return False
    if any(
        path.endswith(x)
        for x in (".css", ".js", ".png", ".jpg", ".gif", ".ico", ".svg", ".pdf", ".xml", ".rss")
    ):
        return False
    if re.search(r"/20\d{2}(?:\d{2})?(?:/\d{1,2})?/", path):
        return True
    if re.search(r"content_\d+|t20\d{6,}_|newsdetail_forward_|doc-[\w]+\.s?html", path, re.I):
        return True
    if "thepaper.cn" in (p.hostname or "") and re.search(r"newsDetail|detail_", path, re.I):
        return True
    if "jiemian.com" in (p.hostname or "") and re.search(r"/article/|/news/", path):
        return True
    parts = [x for x in path.strip("/").split("/") if x]
    if re.search(r"\.(s?html?)$", path) and len(parts) >= 2:
        return True
    if len(parts) >= 2 and parts[0] in ("s", "article", "articles", "a", "n", "detail"):
        return True
    return False


def is_hub_or_home_url(url: str) -> bool:
    """站点根或过浅栏目/列表页（不可作为「新闻页」交付）。"""
    try:
        p = urlparse(normalize_url(url))
    except Exception:
        return True
    path = (p.path or "/").rstrip("/") or "/"
    if path == "/":
        return True
    if looks_like_article_url(url):
        return False
    low = path.lower()
    listing_tails = (
        "/xw",
        "/zwdt",
        "/zxfb",
        "/liebiao",
        "/xwfb",
        "/szyw",
        "/tjxw",
        "/index",
        "/index.htm",
        "/index.html",
        "/politics",
        "/fortune",
        "/top/summary",
    )
    if any(low.endswith(t) for t in listing_tails):
        return True
    parts = [x for x in path.strip("/").split("/") if x]
    if len(parts) <= 2 and not re.search(r"\.(s?html?)$", low):
        return True
    return False


def _clean_anchor_text(raw: str) -> str:
    t = _TAG_RE.sub("", raw or "")
    t = _WS_RE.sub(" ", t).strip()
    t = t.replace("&nbsp;", " ").replace("&amp;", "&")
    return t[:120]


def extract_candidates_from_html(html: str, *, base_url: str, region: str) -> list[ArticleCandidate]:
    out: list[ArticleCandidate] = []
    seen: set[str] = set()
    for href, inner in _HREF_RE.findall(html or ""):
        full = urljoin(base_url, href).split("#")[0].split("?")[0]
        full = normalize_url(full)
        if full in seen or not looks_like_article_url(full):
            continue
        host = (urlparse(full).hostname or "").lower()
        platform = match_platform_name(host, region) or host
        title = _clean_anchor_text(inner)
        if len(title) < 6:
            continue
        if title in ("首页", "更多", "下一页", "上一页", "返回", "English"):
            continue
        seen.add(full)
        out.append(ArticleCandidate(title=title, url=full, platform=platform))
    return out


async def fetch_weibo_hot_topics(client: httpx.AsyncClient, *, limit: int = 20) -> list[str]:
    """抓取微博热搜词条，作为社会热点线索（不一定有可验文章链）。"""
    try:
        resp = await client.get(WEIBO_HOT_URL)
        if resp.status_code >= 400:
            return []
        html = resp.text
        topics: list[str] = []
        seen: set[str] = set()
        for m in _WEIBO_TEXT_RE.finditer(html):
            title = _clean_anchor_text(m.group(1))
            if len(title) < 2 or title in seen:
                continue
            if title in ("热搜", "更多", "广告"):
                continue
            seen.add(title)
            topics.append(title)
            if len(topics) >= limit:
                break
        if not topics:
            # 兜底：任意带 weibo 详情的锚文本
            for _href, inner in _WEIBO_HOT_RE.findall(html):
                title = _clean_anchor_text(inner)
                if len(title) < 2 or title in seen:
                    continue
                seen.add(title)
                topics.append(title)
                if len(topics) >= limit:
                    break
        log.info("weibo_hot topics=%s", len(topics))
        return topics
    except Exception as exc:  # noqa: BLE001
        log.debug("weibo hot fail: %s", exc)
        return []


async def discover_article_candidates(
    region: str,
    *,
    limit: int = 40,
    probe: bool = True,
    topics: str | None = None,
) -> list[ArticleCandidate]:
    """抓取列表页，返回带标题的文章候选（可选再验链）。"""
    from goalos.life_goals.topic_filter import extra_listings_for_topics, text_matches_topics

    listings: list[tuple[str, str]] = []
    # 主题专属列表优先，提高粮食/房价等命中率
    if topics:
        listings.extend(extra_listings_for_topics(topics))
    listings.extend(SEED_LISTING_URLS.get((region or "中国").strip(), SEED_LISTING_URLS["中国"]))
    for name, url in seed_hubs_for_region(region):
        listings.append((name, url))
    # 去重保序
    seen_list: set[str] = set()
    uniq: list[tuple[str, str]] = []
    for name, url in listings:
        if url in seen_list:
            continue
        seen_list.add(url)
        uniq.append((name, url))
    listings = uniq

    collected: list[ArticleCandidate] = []
    seen_url: set[str] = set()
    async with httpx.AsyncClient(
        timeout=14.0,
        headers={
            "User-Agent": BROWSER_UA,
            "Accept": "text/html,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
        },
        follow_redirects=True,
    ) as client:
        async def collect(list_url: str) -> list[ArticleCandidate]:
            try:
                resp = await client.get(list_url, timeout=7)
                resp.raise_for_status()
                if "charset=" not in resp.headers.get("content-type", "").lower():
                    charset = re.search(rb"charset=[\"']?(gb2312|gbk|gb18030)", resp.content[:4000], re.I)
                    if charset:
                        resp.encoding = "gb18030"
                return extract_candidates_from_html(resp.text, base_url=str(resp.url), region=region)
            except Exception as exc:
                log.debug("discover list fail %s: %s", list_url, exc)
                return []

        for start in range(0, len(listings), 5):
            batches = await asyncio.gather(*(collect(url) for _, url in listings[start:start + 5]))
            for batch in batches:
                for c in batch:
                    if c.url not in seen_url:
                        seen_url.add(c.url)
                        collected.append(c)
            if sum(text_matches_topics(c.title, topics) for c in collected) >= min(limit, 16):
                break

        if not probe:
            return collected[:limit]

        # 社会媒体候选优先验链，避免官方源占满配额
        social_hosts = (
            "thepaper.cn",
            "sina.com",
            "163.com",
            "qq.com",
            "jiemian.com",
            "cls.cn",
            "yicai.com",
            "chinanews.com",
            "guancha.cn",
            "weibo.com",
        )

        def _social_first(c: ArticleCandidate) -> tuple[int, str]:
            host = (urlparse(c.url).hostname or "").lower()
            social = 0 if any(h in host for h in social_hosts) else 1
            return (social, c.title)

        collected.sort(key=lambda c: (not text_matches_topics(c.title, topics), _social_first(c)))
        verified: list[ArticleCandidate] = []
        # Only probe matching articles for a targeted edition. Never substitute unrelated headlines.
        candidates = [c for c in collected if not topics or text_matches_topics(c.title, topics)]
        for start in range(0, min(len(candidates), limit * 2), 6):
            batch = candidates[start:start + 6]
            checks = await asyncio.gather(*(
                check_url(c.url, region=region, client=client, llm_platform=c.platform) for c in batch
            ), return_exceptions=True)
            for c, check in zip(batch, checks):
                if isinstance(check, BaseException) or not check.ok:
                    continue
                final = check.final_url or c.url
                if not is_hub_or_home_url(final) and not any(v.url == final for v in verified):
                    verified.append(ArticleCandidate(title=c.title, url=final, platform=check.platform or c.platform, excerpt=check.excerpt))
            if len(verified) >= limit:
                break
    log.info("article_discover region=%s candidates=%s", region, len(verified if probe else collected))
    return verified[:limit] if probe else collected[:limit]


def format_candidates_for_prompt(cands: list[ArticleCandidate], *, max_n: int = 28) -> str:
    if not cands:
        return ""
    lines = ["以下为已抓取并验链通过的「文章页」链接，每条 event 的 url 必须从中原样选用（禁止改成站点首页）："]
    for i, c in enumerate(cands[:max_n], 1):
        lines.append(f"{i}. [{c.platform}] {c.title} → {c.url}")
        if c.excerpt:
            lines.append(f"原文摘录（仅作证据）：{c.excerpt}")
    return "\n".join(lines)


def format_hot_topics_for_prompt(topics: list[str], *, max_n: int = 15) -> str:
    if not topics:
        return (
            "本期未筛到与关注主题直接相关的微博热搜；不要硬塞无关热搜，"
            "仍须保证官方/央媒与社会新闻机构来源搭配。"
        )
    lines = [
        "以下为与关注主题相关的微博热搜/社会热点（优先纳入至少一条方向的 sources，并配可打开的媒体文章链）："
    ]
    for i, t in enumerate(topics[:max_n], 1):
        lines.append(f"{i}. {t}")
    return "\n".join(lines)
