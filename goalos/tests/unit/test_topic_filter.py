from goalos.life_goals.topic_filter import (
    contains_uncertain_claim,
    filter_candidates_by_topic,
    filter_texts_by_topic,
    is_empty_placeholder,
    is_substantive_topic_event,
    scrub_uncertain_sentences,
    text_matches_topics,
)
from goalos.life_goals.news_pipeline import _source_fits_event


def test_grain_topic_match():
    assert text_matches_topics("甘肃粮食产量创新高", "粮食安全")
    assert text_matches_topics("农业农村部部署春耕", "粮食安全")
    assert not text_matches_topics("载人航天任务清单公布", "粮食安全")
    assert not text_matches_topics("92号汽油重回7元时代", "粮食安全")


def test_housing_topic_match():
    assert text_matches_topics("70城房价指数公布", "房价")
    assert text_matches_topics("多地优化房贷政策", "粮食安全、房价")
    assert not text_matches_topics("消费电子涨价", "房价")


def test_reject_empty_placeholder():
    title = "粮食安全与房价本周均无新增公开信息，检索结果与主题无关"
    assert is_empty_placeholder(title)
    assert not is_substantive_topic_event(title, "无", "没有一条直接涉及", "粮食安全、房价")


def test_filter_weibo_hot():
    hot = ["春耕备耕农资保供", "A股成交额新低", "冬小麦苗情调度", "二手房成交回暖"]
    got = filter_texts_by_topic(hot, "粮食安全、房价")
    assert "春耕备耕农资保供" in got
    assert "冬小麦苗情调度" in got
    assert "二手房成交回暖" in got
    assert "A股成交额新低" not in got


def test_filter_candidates_no_offtopic_padding():
    class C:
        def __init__(self, title: str, url: str):
            self.title = title
            self.url = url
            self.platform = "x"

    cands = [
        C("体育赛事集锦", "https://news.sina.com.cn/a.htm"),
        C("农业农村部部署春耕", "https://www.moa.gov.cn/xw/a.htm"),
        C("AI新品发布", "https://news.sina.com.cn/b.htm"),
    ]
    hit = filter_candidates_by_topic(cands, "粮食安全", limit=10)
    assert len(hit) == 1
    assert "春耕" in hit[0].title


def test_scrub_uncertain_sentences():
    raw = (
        "农业农村部发布寒潮风险提示，要求加强冬小麦防护。"
        "目前尚无灾情损失和应对成效的公开结果。"
        "两部门引导地方提前防范。"
    )
    assert contains_uncertain_claim(raw)
    cleaned = scrub_uncertain_sentences(raw)
    assert "尚无" not in cleaned
    assert "寒潮风险提示" in cleaned
    assert "提前防范" in cleaned


def test_source_fits_same_event_only():
    topics = "粮食安全"
    title_cold = "寒潮与低温冻害风险提示发布，冬春农业生产面临天气考验"
    assert _source_fits_event(
        "农业农村部 中国气象局联合发布农业低温寒冻害风险提示", title_cold, topics
    )
    assert not _source_fits_event("一株玉米的高产密码", title_cold, topics)

    title_clue = "农产品质量安全监管加码，违法线索有奖征集启动"
    assert _source_fits_event(
        "关于有奖征集农药兽药生产经营使用违法线索的公告", title_clue, topics
    )
    assert not _source_fits_event(
        "全球首个FAO动物营养与饲料参考中心落户中国农科院", title_clue, topics
    )
