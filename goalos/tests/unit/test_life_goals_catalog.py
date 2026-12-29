from goalos.life_goals.catalog import (
    GOAL_KINDS,
    default_life_config,
    get_profile,
    list_profiles,
    require_kind,
    strip_inbox_keep,
)
from goalos.life_goals.reco_pipeline import cap_reco_payload, reco_quota_line, reco_result_limit
from goalos.schemas.enums import GoalKind, ToneStyle


def test_exactly_six_default_kinds():
    assert set(GOAL_KINDS) == set(GoalKind)
    assert len(list_profiles()) == 6
    assert get_profile(GoalKind.LEARN_TECH).default_cadence == "daily"


def test_tone_split():
    assert get_profile(GoalKind.NEWS_BRIEF).tone == ToneStyle.RIGOROUS
    assert get_profile(GoalKind.TRIP_PLAN).tone == ToneStyle.HUMANIZED
    assert get_profile(GoalKind.MEDIA_RECO).tone == ToneStyle.HUMANIZED


def test_memory_namespaces_isolated():
    nss = {get_profile(k).memory_namespace for k in GoalKind}
    assert len(nss) == 6


def test_reco_requires_only_cadence_and_inbox_is_not_capped():
    for kind in (GoalKind.MEDIA_RECO, GoalKind.NOVEL_RECO):
        profile = get_profile(kind)
        assert profile.required_fields == ("cadence",)
        assert profile.optional_fields[0] == "reco_count"
        assert "inbox_keep" not in profile.optional_fields
    for profile in GOAL_KINDS.values():
        assert "inbox_keep" not in profile.required_fields
        assert "inbox_keep" not in profile.optional_fields
        assert "inbox_keep" not in profile.memory_keys
    cfg = default_life_config(GoalKind.NEWS_BRIEF)
    assert "inbox_keep" not in cfg
    kept = strip_inbox_keep({"inbox_keep": 5, "preferences": {"inbox_keep": 10, "topics": ["股市"]}})
    assert "inbox_keep" not in kept
    assert kept["preferences"] == {"topics": ["股市"]}


def test_reco_quota_follows_count_when_set():
    assert reco_quota_line("novel_reco", {}) == ""
    assert reco_result_limit("novel_reco", {}) is None
    novel = reco_quota_line("novel_reco", {"reco_count": 4})
    assert "最多推荐 4 本" in novel
    assert "实际" in novel
    media = reco_quota_line("media_reco", {"reco_count": "3"})
    assert "最多推荐 3 部" in media
    assert reco_quota_line("novel_reco", {"reco_count": 0}) == ""
    assert reco_result_limit("novel_reco", {"reco_count": 0}) is None
    assert "大众热点最多 2 部" in reco_quota_line("media_reco", {"hot_count": 2, "niche_count": 1})
    assert reco_result_limit("media_reco", {"hot_count": 2, "niche_count": 1}) == 3


def test_cap_reco_payload_keeps_short_list_and_truncates_by_rank():
    short = {"sections": [{"title": "书单", "items": [{"name": "甲", "rank": 1}]}]}
    assert cap_reco_payload(short, 5) is short
    assert cap_reco_payload(short, None) is short

    over = {
        "sections": [
            {
                "title": "热点",
                "items": [
                    {"name": "第六", "rank": 6},
                    {"name": "第一", "rank": 1},
                    {"name": "第三", "rank": 3},
                ],
            },
            {
                "title": "小众",
                "items": [
                    {"name": "第二", "rank": 2},
                    {"name": "第四", "rank": 4},
                    {"name": "第五", "rank": 5},
                ],
            },
        ]
    }
    capped = cap_reco_payload(over, 5)
    names = [item["name"] for sec in capped["sections"] for item in sec["items"]]
    assert "第六" not in names
    assert set(names) == {"第一", "第二", "第三", "第四", "第五"}

    plain = {"sections": [{"title": "书单", "items": [{"name": str(i)} for i in range(8)]}]}
    kept = [item["name"] for item in cap_reco_payload(plain, 5)["sections"][0]["items"]]
    assert kept == ["0", "1", "2", "3", "4"]


def test_require_kind_rejects_unknown():
    try:
        require_kind("agent_harness")
        assert False, "should reject"
    except ValueError as e:
        assert "不支持" in str(e) or "默认" in str(e)
