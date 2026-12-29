from goalos.services.goal_chat import missing_chat_facts, wants_chat_produce
from goalos.services.observe_metrics import METRIC_SPECS


def test_chat_produce_intent():
    assert wants_chat_produce("帮我生成本期清单")
    assert wants_chat_produce("生成方案")
    assert wants_chat_produce("重新生成一份报告")
    assert wants_chat_produce("写一份行程")
    assert not wants_chat_produce("怎么生成方案")
    assert not wants_chat_produce("今天天气怎么样")
    assert not wants_chat_produce("打开旅游清单看看")


def test_missing_chat_facts_ignore_vague_time():
    assert missing_chat_facts(
        "trip_plan",
        {"出发地": "北京", "抵达地": "日本", "出发时间": "同样时间安排", "返回时间": "", "人数": "3", "预算": "4000元"},
    ) == ["出发时间", "返回时间"]
    assert missing_chat_facts("news_brief", {"报道主题": "粮食安全"}) == []
    assert missing_chat_facts("news_brief", {}) == ["报道主题"]


def test_observe_metrics_cover_section_20_3():
    labels = [label for _group, label in METRIC_SPECS]
    assert len(labels) == 33
    assert len(labels) == len(set(labels))
    assert "Goal 完成率" in labels
    assert "Verifier 通过率" in labels
    assert "幂等命中次数" in labels
    assert "Sandbox 资源使用量" in labels
