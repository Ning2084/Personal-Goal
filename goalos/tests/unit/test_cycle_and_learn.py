from datetime import date, datetime, timezone

from goalos.db.models import GoalRow

from goalos.life_goals.cycle_diff import (
    diff_cycles,
    earlier_schedule_snapshots,
    format_week_compare,
    has_prior_records,
    item_key,
    latest_earlier_snapshot,
    shift_chapter_marks,
    strip_continuation_chapter,
    tighten_chapter_spacing,
    write_week_compare,
)
from goalos.life_goals.catalog import get_profile
from goalos.life_goals.learn_pipeline import (
    apply_review,
    build_study_plan,
    focus_for_today,
    long_goal_title,
    merge_progress,
    normalize_week_points,
    normalize_week_specs,
    plan_is_thin,
    submit_day,
    week_needs_review,
)
from goalos.schemas.enums import GoalKind


def test_cycle_diff_added_continued_dropped():
    previous = [
        {
            "period": "上期",
            "items": [
                {"title": "旧闻", "urls": [{"url": "https://a.example/1"}]},
                {"title": "还在", "urls": [{"url": "https://a.example/2"}]},
            ],
        }
    ]
    current = [
        {"title": "还在", "urls": [{"url": "https://a.example/2"}]},
        {"title": "新闻", "urls": [{"url": "https://a.example/3"}]},
    ]
    delta = diff_cycles(previous, current)
    assert delta["added"] == ["新闻"]
    assert delta["continued"] == ["还在"]
    assert delta["dropped"] == ["旧闻"]
    assert "还在" in delta["continued"]
    assert "新闻" not in delta["continued"]
    assert "旧闻" not in delta["continued"]
    assert item_key(current[0]).startswith("url:")
    chapter = format_week_compare("上周采取的是还在。这周继续采取还在，并往下核对同一来源。")
    assert chapter.splitlines()[0] == "一、上周对比"
    assert "\n\n" not in chapter
    assert chapter.splitlines()[1].startswith("上周采取")
    spaced = tighten_chapter_spacing("一、上周对比\n\n上周采取还在。这周继续。\n\n二、事件列表\n\n1. 还在")
    assert "一、上周对比\n上周采取" in spaced
    assert "二、事件列表\n1. 还在" in spaced
    shifted = shift_chapter_marks("一、事件列表\n\n二、事件详述")
    assert shifted.startswith("二、事件列表")
    assert "三、事件详述" in shifted
    manual = [{"period": "2026-12-21 00:00 ~ 2026-12-28 00:00", "source": "manual", "items": [{"title": "还在"}]}]
    first = datetime(2026, 11, 28, tzinfo=timezone.utc)
    assert earlier_schedule_snapshots(manual, window_start=first) == []
    later = datetime(2026, 12, 12, tzinfo=timezone.utc)
    prior = earlier_schedule_snapshots(
        [{"period": "2026-11-28 00:00 ~ 2026-12-05 00:00", "source": "schedule", "items": [{"title": "还在"}]}],
        window_start=later,
    )
    assert len(prior) == 1
    stripped = strip_continuation_chapter("一、延续\n\n还在\n\n二、事件列表\n\n1. 还在")
    assert "延续" not in stripped
    assert "二、事件列表" in stripped
    renamed = strip_continuation_chapter("一、上周对比\n上周采取还在。这周继续。\n二、事件列表")
    assert "上周对比" not in renamed
    assert "上周采取" not in renamed
    assert "二、事件列表" in renamed
    assert has_prior_records([]) is False
    assert has_prior_records([{"items": []}]) is False
    assert has_prior_records(previous) is True


def test_continuation_uses_last_week_practice_not_this_chapter():
    older = {
        "period": "2026-11-29 00:00 ~ 2026-12-06 00:00",
        "source": "schedule",
        "items": [{"title": "更早的政策", "urls": [{"url": "https://a.example/new"}]}],
    }
    last_week = {
        "period": "2026-12-06 00:00 ~ 2026-12-13 00:00",
        "source": "schedule",
        "items": [
            {
                "title": "上周科技特派员巡讲",
                "urls": [{"url": "https://a.example/old"}, {"url": "https://a.example/shared"}],
            }
        ],
    }
    current = [
        {
            "title": "本期事件列表里的新章节名",
            "urls": [{"url": "https://a.example/new"}, {"url": "https://a.example/shared"}],
        }
    ]
    window = datetime(2026, 12, 13, tzinfo=timezone.utc)
    latest = latest_earlier_snapshot(earlier_schedule_snapshots([older, last_week], window_start=window))
    assert latest[0]["items"][0]["title"] == "上周科技特派员巡讲"
    delta = diff_cycles(latest, current)
    assert delta["continued"] == ["上周科技特派员巡讲"]
    assert "本期事件列表里的新章节名" not in delta["continued"]
    assert "更早的政策" not in delta["continued"]

    class FakeClient:
        async def complete_text(self, system: str, user: str, **kwargs: object) -> str:
            assert "上周科技特派员巡讲" in user
            assert "一段话" in system
            return "上周采取科技特派员巡讲，把技术讲到田间。这周继续采取巡讲，关注点从单纯巡讲转到本期的新章节。"

    paragraph = __import__("asyncio").run(write_week_compare(
        FakeClient(),
        previous=["上周科技特派员巡讲"],
        current=["本期事件列表里的新章节名"],
        continued=delta["continued"],
        added=["本期事件列表里的新章节名"],
    ))
    text = format_week_compare(paragraph)
    assert text.splitlines()[0] == "一、上周对比"
    assert "上周采取科技特派员巡讲" in text
    assert "这周继续采取巡讲" in text
    assert "\n\n" not in text


def test_learn_points_come_from_model_payload():
    profile = get_profile(GoalKind.LEARN_TECH)
    assert "stack_targets" not in profile.required_fields
    assert "stack_targets" not in profile.optional_fields
    points = normalize_week_points(
        {
            "points": [
                "请求循环",
                "工具调用",
                {"title": "记忆写入"},
                "审批边界",
                "请求循环",
                "失败重试",
                "评测样本",
                "上线检查",
                "复盘记录",
            ]
        }
    )
    assert points == ["请求循环", "工具调用", "记忆写入", "审批边界", "失败重试", "评测样本", "上线检查", "复盘记录"]
    try:
        normalize_week_points({"points": ["只有一条"]})
        assert False, "should reject short lists"
    except ValueError as exc:
        assert "不足" in str(exc)


def test_learn_review_replans_without_marking_passed():
    goal = GoalRow(
        title="学 SQL",
        kind="learn_tech",
        description="",
        life_config={"preferences": {"tech_name": "SQL", "weekly_hours": 5, "stack_targets": "查询、索引"}},
    )
    study = build_study_plan(goal, today=date(2026, 1, 1))
    assert len(study["weeks"]) == 8
    assert "查询" in focus_for_today(study, date(2026, 1, 1))
    assert week_needs_review(study, date(2026, 1, 6)) is False
    assert week_needs_review(study, date(2026, 1, 7)) is True
    failed = apply_review(study, passed=False, note="索引还不会", today=date(2026, 1, 7))
    week = failed["weeks"][0]
    assert week["status"] == "pending"
    assert failed["current_week"] == 1
    assert week["note"] == "索引还不会"
    assert week["due_on"] == "2026-01-14"
    assert failed["weeks"][1]["title"] != "再练：查询"
    passed = apply_review(failed, passed=True, note="可以了", today=date(2026, 1, 14))
    assert passed["current_week"] == 2
    assert passed["weeks"][0]["status"] == "passed"
    assert passed["weeks"][1]["started_on"] == "2026-01-14"
    marked = submit_day(passed, date(2026, 1, 14))
    assert "2026-01-14" in marked["weeks"][1]["day_done"]
    assert long_goal_title({"goal_theme": "学技术", "tech_name": "PostgreSQL", "week_count": 8}) == "8周学习PostgreSQL"
    assert long_goal_title({"goal_theme": "减肥", "week_count": 12}) == "12周减肥"
    assert plan_is_thin(study) is True
    evidence = "官方文档 https://www.postgresql.org/docs/current/tutorial.html"
    specs = normalize_week_specs(
        {
            "weeks": [
                {
                    "title": "第1周 安装并连上",
                    "requirements": ["用官方包启动数据库并执行 SELECT version()。", "新建业务库和专用用户后再连一次。"],
                    "acceptance": "能用专用用户查出版本号。",
                    "sources": ["https://www.postgresql.org/docs/current/tutorial.html", "https://evil.example/no"],
                },
                {
                    "title": "写出增删改查",
                    "requirements": ["建一张业务表并插入三行。", "用 WHERE 和 ORDER BY 各查一次。"],
                    "acceptance": "能独立完成一张表的增删改查。",
                    "sources": [],
                },
            ]
        },
        2,
        evidence,
    )
    assert specs[0]["title"] == "安装并连上"
    assert specs[0]["sources"] == ["https://www.postgresql.org/docs/current/tutorial.html"]
    detailed = build_study_plan(goal, today=date(2026, 1, 1), specs=specs)
    assert plan_is_thin(detailed) is False
    assert "SELECT version" in focus_for_today(detailed, date(2026, 1, 1))
    kept = merge_progress(passed, detailed)
    assert kept["current_week"] == 2
    assert kept["weeks"][0]["status"] == "passed"
    assert "专用用户" in kept["weeks"][0]["requirements"][1]
