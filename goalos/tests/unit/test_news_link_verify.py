from goalos.life_goals.article_discover import is_hub_or_home_url, looks_like_article_url
from goalos.life_goals.link_verify import EventDraft, host_allowed, normalize_url, parse_events_from_json
from goalos.life_goals.news_pipeline import format_news_body
from goalos.life_goals.news_sources import allowlist_domains, match_platform_name


def test_allowlist_china():
    allow = allowlist_domains("中国")
    assert host_allowed("www.news.cn", allow)
    assert host_allowed("www.people.com.cn", allow)
    assert not host_allowed("random-blog.com", allow)
    assert match_platform_name("news.cn", "中国")


def test_hub_urls_rejected_as_article():
    assert is_hub_or_home_url("https://www.news.cn/")
    assert is_hub_or_home_url("https://www.moa.gov.cn/")
    assert is_hub_or_home_url("https://www.stats.gov.cn/")
    assert is_hub_or_home_url("https://www.moa.gov.cn/xw/")
    assert not is_hub_or_home_url("https://www.moa.gov.cn/xw/zxfb/202612/t20261225_6490656.htm")
    assert looks_like_article_url("https://www.gov.cn/yaowen/liebiao/202612/content_7089547.htm")
    assert not looks_like_article_url("https://www.gov.cn/")


def test_format_two_chapters_no_failure_section():
    from goalos.life_goals.link_verify import SourceItem

    events = [
        EventDraft(
            title="秋粮收获与冬小麦播种",
            brief="多地抢收秋粮并推进冬小麦播种。",
            detail="多地要求抢收减损；延误可能推高面粉价格。已安排技术指导。",
            sources=[
                SourceItem(
                    subtitle="农业农村部部署秋粮工作",
                    platform="农业农村部",
                    url="https://www.moa.gov.cn/xw/zxfb/202612/t20261225_6490656.htm",
                    source_kind="official",
                ),
                SourceItem(
                    subtitle="浙江粮食十一连丰",
                    platform="澎湃新闻",
                    url="https://www.thepaper.cn/newsDetail_forward_123",
                    source_kind="local",
                ),
            ],
        ),
    ]
    body = format_news_body(events=events)
    assert "一、事件列表" in body
    assert "二、事件详述" in body
    assert "验链" not in body
    assert "农业农村部部署秋粮工作" not in body
    assert "浙江粮食十一连丰" not in body
    assert "（1）" not in body
    assert "（2）" not in body
    assert "来源：农业农村部。" in body
    assert "来源：澎湃新闻。" in body
    assert "t20261225_6490656.htm" in body
    ch1 = body.split("二、事件详述")[0]
    assert "1. 秋粮收获与冬小麦播种" in ch1
    assert "部署秋粮收获" not in ch1


def test_parse_cluster_sources():
    events = parse_events_from_json(
        {
            "events": [
                {
                    "title": "粮价与保供",
                    "brief": "多地调度粮油保供。",
                    "detail": "节日保供投放增加。",
                    "sources": [
                        {
                            "subtitle": "发改委保供",
                            "platform": "国家发改委",
                            "url": "https://www.ndrc.gov.cn/xwdt/xwfb/202612/t20261224_1410806.html",
                            "source_kind": "official",
                        },
                        {
                            "subtitle": "地方粮价监测",
                            "platform": "澎湃新闻",
                            "url": "https://www.thepaper.cn/newsDetail_forward_999",
                            "source_kind": "local",
                        },
                    ],
                }
            ]
        }
    )
    assert len(events) == 1
    assert len(events[0].sources) == 2
    assert events[0].sources[0].subtitle == "发改委保供"


def test_allowlist_includes_social():
    allow = allowlist_domains("中国")
    assert host_allowed("www.thepaper.cn", allow)
    assert host_allowed("news.sina.com.cn", allow)
    assert match_platform_name("thepaper.cn", "中国") == "澎湃新闻"


def test_self_media_label():
    ev = EventDraft(
        title="t",
        brief="b",
        detail="d",
        platform="某某观察",
        url="https://example.com/a",
        source_kind="self_media",
    )
    assert ev.display_platform() == "自媒体_某某观察"


def test_normalize_url():
    assert normalize_url("https://a.com/x。") == "https://a.com/x"


def test_parse_events():
    events = parse_events_from_json(
        {
            "events": [
                {
                    "title": "A",
                    "brief": "b",
                    "detail": "d",
                    "platform": "新华社",
                    "url": "https://www.news.cn/politics/202612/c.html",
                    "source_kind": "official",
                }
            ]
        }
    )
    assert len(events) == 1
    assert events[0].title == "A"


def test_window_excludes_old_sources_and_extracts_evidence():
    import httpx
    from goalos.life_goals.news_pipeline import within_window
    from goalos.life_goals.link_verify import article_excerpt

    window = "2026-12-25 至 2027-01-01"
    assert not within_window("https://example.org/2026-12-24/doc.shtml", window)
    assert within_window("https://example.org/20270101/doc.shtml", window)
    assert not within_window("https://example.org/2027/01/02/doc.shtml", window)
    text = "这是可用于核对新闻事实的正文段落。" * 3
    resp = httpx.Response(200, html=f"<script><p>bad</p></script><p>{text}</p>")
    assert article_excerpt(resp) == text


def test_regional_scope_keeps_cross_border_news():
    from goalos.life_goals.news_pipeline import region_matches

    assert not region_matches("韩国出口数据公布", "中国")
    assert region_matches("韩国企业在华投资", "中国")
    assert region_matches("韩国出口数据公布", "全球")
