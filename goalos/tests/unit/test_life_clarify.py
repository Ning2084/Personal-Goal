from types import SimpleNamespace

from goalos.life_goals.clarify import (
    clear_satisfied_questions,
    field_already_answered,
    missing_clarifications,
    recommend_for,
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
