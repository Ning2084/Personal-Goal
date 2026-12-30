from types import SimpleNamespace

from goalos.life_goals.clarify import (
    apply_confirmed,
    clear_satisfied_questions,
    field_already_answered,
    holds_generation,
    missing_clarifications,
    recommend_for,
    reply_uses_confirmed,
)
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
