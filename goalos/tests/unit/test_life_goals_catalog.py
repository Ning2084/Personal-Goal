from goalos.life_goals.catalog import (
    GOAL_KINDS,
    default_life_config,
    get_profile,
    list_profiles,
    require_kind,
    strip_inbox_keep,
)
from goalos.life_goals.reco_pipeline import reco_quota_line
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
    assert "正好推荐 4 本" in reco_quota_line("novel_reco", {"reco_count": 4})
    assert "合计正好 3 部" in reco_quota_line("media_reco", {"reco_count": "3"})
    assert reco_quota_line("novel_reco", {"reco_count": 0}) == ""
    assert "大众热点正好 2 部" in reco_quota_line("media_reco", {"hot_count": 2, "niche_count": 1})


def test_require_kind_rejects_unknown():
    try:
        require_kind("agent_harness")
        assert False, "should reject"
    except ValueError as e:
        assert "不支持" in str(e) or "默认" in str(e)
