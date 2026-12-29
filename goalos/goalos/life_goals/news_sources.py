"""新闻报道：按地域维护权威/社会热点平台白名单（验链用）。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class NewsPlatform:
    name_zh: str
    domains: tuple[str, ...]
    note: str = ""


# 域名匹配：url 的 host 等于或以其子域形式结尾
CHINA_PLATFORMS: tuple[NewsPlatform, ...] = (
    # 主流媒体 / 社会热点
    NewsPlatform("澎湃新闻", ("thepaper.cn",)),
    NewsPlatform("新浪新闻", ("sina.com.cn", "sina.cn")),
    NewsPlatform("网易新闻", ("163.com",)),
    NewsPlatform("腾讯新闻", ("qq.com",)),
    NewsPlatform("界面新闻", ("jiemian.com",)),
    NewsPlatform("财联社", ("cls.cn",)),
    NewsPlatform("第一财经", ("yicai.com",)),
    NewsPlatform("微博", ("weibo.com", "weibo.cn")),
    NewsPlatform("观察者网", ("guancha.cn",)),
    NewsPlatform("中国新闻网", ("chinanews.com.cn", "chinanews.com")),
    # 官方 / 央媒
    NewsPlatform("新华社/新华网", ("news.cn", "xinhuanet.com", "xinhua.org")),
    NewsPlatform("人民网", ("people.com.cn",)),
    NewsPlatform("中国政府网", ("www.gov.cn", "gov.cn")),
    NewsPlatform("央视网/央视新闻", ("cctv.com", "cn.chinadaily.com.cn")),
    NewsPlatform("中国日报", ("chinadaily.com.cn",)),
    NewsPlatform("国家统计局", ("stats.gov.cn",)),
    NewsPlatform("农业农村部", ("moa.gov.cn",)),
    NewsPlatform("国家发改委", ("ndrc.gov.cn",)),
    NewsPlatform("海关总署", ("customs.gov.cn",)),
)

US_PLATFORMS: tuple[NewsPlatform, ...] = (
    NewsPlatform("Reuters", ("reuters.com",)),
    NewsPlatform("Associated Press", ("apnews.com",)),
    NewsPlatform("USDA", ("usda.gov",)),
    NewsPlatform("White House", ("whitehouse.gov",)),
    NewsPlatform("NPR", ("npr.org",)),
)

INTL_PLATFORMS: tuple[NewsPlatform, ...] = (
    NewsPlatform("Reuters", ("reuters.com",)),
    NewsPlatform("Associated Press", ("apnews.com",)),
    NewsPlatform("联合国粮农组织 FAO", ("fao.org",)),
    NewsPlatform("世界贸易组织 WTO", ("wto.org",)),
    NewsPlatform("BBC", ("bbc.com", "bbc.co.uk")),
)

REGION_PLATFORMS: dict[str, tuple[NewsPlatform, ...]] = {
    "中国": CHINA_PLATFORMS,
    "美国": US_PLATFORMS,
    "国际": INTL_PLATFORMS,
}


def platforms_for_region(region: str | None) -> tuple[NewsPlatform, ...]:
    key = (region or "中国").strip()
    return REGION_PLATFORMS.get(key, CHINA_PLATFORMS)


def allowlist_domains(region: str | None) -> set[str]:
    out: set[str] = set()
    for p in platforms_for_region(region):
        out.update(p.domains)
    return out


# 验链可先探测的栏目页
SEED_HUB_URLS: dict[str, tuple[tuple[str, str], ...]] = {
    "中国": (
        ("澎湃新闻", "https://www.thepaper.cn/"),
        ("新浪新闻", "https://news.sina.com.cn/"),
        ("新华网", "https://www.news.cn/"),
        ("人民网", "https://www.people.com.cn/"),
        ("央视网", "https://www.cctv.com/"),
        ("中国政府网", "https://www.gov.cn/"),
    ),
    "美国": (
        ("Reuters", "https://www.reuters.com/"),
        ("USDA", "https://www.usda.gov/"),
    ),
    "国际": (
        ("Reuters", "https://www.reuters.com/"),
        ("FAO", "https://www.fao.org/"),
    ),
}


def seed_hubs_for_region(region: str | None) -> tuple[tuple[str, str], ...]:
    key = (region or "中国").strip()
    return SEED_HUB_URLS.get(key, SEED_HUB_URLS["中国"])


def platform_hint_text(region: str | None) -> str:
    lines = [
        "来源须混合「社会热点媒体」与「官方通报」，禁止整期只写政府网/部门官网口径。",
        "推荐域名（交付须为具体文章页，禁止站点首页）：",
    ]
    for p in platforms_for_region(region):
        lines.append(f"- {p.name_zh}（{', '.join(p.domains)}）")
    return "\n".join(lines)


def match_platform_name(host: str, region: str | None) -> str | None:
    host = host.lower().removeprefix("www.")
    for p in platforms_for_region(region):
        for d in p.domains:
            d = d.lower().removeprefix("www.")
            if host == d or host.endswith("." + d):
                return p.name_zh
    return None
