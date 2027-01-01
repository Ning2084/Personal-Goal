from types import SimpleNamespace

from goalos.life_goals.clarify import (
    absorb_stated,
    apply_confirmed,
    clear_satisfied_questions,
    field_already_answered,
    holds_generation,
    missing_clarifications,
    recommend_for,
    reply_uses_confirmed,
)
from goalos.life_goals.interrupts import fallback_interrupts, kind_parameter_interrupts
from goalos.schemas.enums import GoalStatus


def test_location_in_preferences_is_not_asked_again():
    missing = missing_clarifications(
        ("location", "party_size", "meal_slot"),
        description="任务类型：饭馆推荐。 当前位置 / 商圈：中关村。 人数：2。 餐次：午饭。",
        prefs={"location": "中关村", "party_size": 2, "meal_slot": "午饭"},
    )
    assert missing == []


def test_plain_address_label_counts_even_without_old_keywords():
    assert field_already_answered(
        "location",
        description="当前位置 / 商圈：三里屯。",
        prefs={},
    )


def test_empty_location_still_asks():
    missing = missing_clarifications(
        ("location", "party_size", "meal_slot"),
        description="任务类型：饭馆推荐。 人数：2。 餐次：午饭。",
        prefs={"party_size": 2, "meal_slot": "午饭"},
    )
    assert missing == ["请填写当前地点或定位"]


def test_week_recommendation_uses_the_written_count_not_a_week_index():
    text = "目标已定：8 周做出一个能跑的智能体。第 1 周：写出第一条消息。"
    got = recommend_for("请填写周数", text)
    assert got["value"] == "8周"
    assert got["recommended"] is True


def test_confirmed_week_is_written_into_the_fields_the_plan_reads():
    prefs, desc = apply_confirmed({"week_count": 8}, "8 周做出一个能跑的智能体。第 1 周写接口。", "请填写周数", "12周")
    assert prefs["week_count"] == 12
    assert "12周做出" in desc
    assert "第 1 周" in desc


def test_reply_must_contain_the_confirmed_week():
    assert reply_uses_confirmed("按 12 周安排，每周一件事。", "请填写周数", "12周")
    assert not reply_uses_confirmed("先做一个能跑的版本。", "请填写周数", "12周")


def test_week_recommendation_falls_back_when_nothing_is_written():
    got = recommend_for("请填写周数", "还没写周期")
    assert got["value"] == "8周"


def test_clear_stuck_waiting_user_when_location_present():
    goal = SimpleNamespace(
        kind="dining_reco",
        description="当前位置 / 商圈：中关村。 人数：2。 餐次：午饭。",
        life_config={"preferences": {"location": "中关村", "party_size": 2, "meal_slot": "午饭"}},
        clarifying_questions=["请填写当前地点或定位"],
        status=GoalStatus.WAITING_USER.value,
    )
    assert clear_satisfied_questions(goal) is True
    assert goal.clarifying_questions == []
    assert goal.status == GoalStatus.DRAFT.value


def test_written_weeks_are_not_asked_again():
    text = "创建8周学习agent开发目标"
    missing = missing_clarifications(("goal_text", "week_count"), description=text, prefs={})
    assert missing == []
    prefs = absorb_stated(text, {})
    assert prefs["week_count"] == 8
    gaps = fallback_interrupts(text, prefs)
    assert [item["key"] for item in gaps] == ["language"]
    assert [opt["value"] for opt in gaps[0]["options"]] == ["Python", "Java"]


def test_agent_goal_without_weeks_asks_period_and_language_together():
    gaps = fallback_interrupts("创建一个agent开发项目", {"goal_text": "创建一个agent开发项目"})
    assert [item["key"] for item in gaps] == ["week_count", "language"]


def test_news_chip_asks_parameters_instead_of_using_defaults():
    gaps = kind_parameter_interrupts("news_brief", "帮我做一期新闻报道", {})
    assert [item["key"] for item in gaps] == ["topics", "region", "content_language", "cadence"]
    assert all(not opt["recommended"] for item in gaps for opt in item["options"])


def test_news_skips_parameters_already_written():
    gaps = kind_parameter_interrupts("news_brief", "每周关注股市，地域中国，中文", {})
    assert [item["key"] for item in gaps] == []


def test_media_chip_still_asks_type_and_cadence():
    gaps = kind_parameter_interrupts("media_reco", "帮我推荐影视", {})
    assert [item["key"] for item in gaps] == ["media_types", "genres", "cadence"]


def test_dining_skips_party_and_meal_when_written():
    gaps = kind_parameter_interrupts("dining_reco", "公司附近 2人 午饭", {})
    assert [item["key"] for item in gaps] == []


def test_closing_plan_can_be_turned_off():
    from goalos.life_goals.delivery import delivery_enabled, sync_schedule_flags

    goal = SimpleNamespace(
        kind="learn_tech",
        life_config={"preferences": {"week_count": 8, "daily_focus": True}, "delivery": {"enabled": True, "summary": "按8周推进"}},
    )
    assert delivery_enabled(goal) is True
    sync_schedule_flags(goal, False)
    goal.life_config["delivery"] = {"enabled": False, "summary": "按8周推进"}
    assert goal.life_config["preferences"]["daily_focus"] is False
    assert delivery_enabled(goal) is False


def test_news_closing_names_the_confirmed_plan():
    from goalos.life_goals.delivery import plan_copy

    goal = SimpleNamespace(
        kind="news_brief",
        title="新闻报道",
        life_config={"preferences": {"region": "中国", "topics": "股市", "cadence": "weekly"}, "cadence": "weekly"},
    )
    copied = plan_copy(goal)
    assert copied is not None
    ask, summary = copied
    assert "中国" in ask and "每周" in ask and "股市" in ask
    assert "主动" in summary


def test_habit_goal_does_not_ask_for_a_programming_language():
    gaps = fallback_interrupts("8周每天阅读20页", {})
    assert gaps == []


def test_long_goal_without_weeks_still_asks_and_holds_generation():
    missing = missing_clarifications(
        ("goal_text", "week_count"),
        description="帮我建立一个长期目标：创建一个agent开发项目",
        prefs={"goal_text": "创建一个agent开发项目"},
    )
    assert missing == ["请填写周数"]
    assert holds_generation(missing) is True
    assert holds_generation(missing, confirm="8周") is False
    assert holds_generation([]) is False
