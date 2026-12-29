from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from goalos.services.cadence import (
    PeriodWindow,
    clear_stale_produce_job,
    due_period_windows,
    format_window_range_for_title,
    inbox_report_title,
    is_period_due,
    is_produce_job_running,
    manual_search_window,
    period_anchor,
    reset_schedule_anchor_on_pause,
    resolve_cadence,
)
from goalos.services.life_results import _title_matches_window_range


def _goal(**kwargs):
    base = {
        "kind": "news_brief",
        "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc),
        "life_config": {"cadence": "weekly"},
    }
    base.update(kwargs)
    return SimpleNamespace(**base)


def test_not_due_right_after_create():
    g = _goal(created_at=datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert is_period_due(g, now=datetime(2026, 12, 1, 12, tzinfo=timezone.utc)) is False


def test_first_due_after_one_interval_from_create():
    g = _goal(created_at=datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert is_period_due(g, now=datetime(2026, 12, 8, tzinfo=timezone.utc)) is True


def test_not_due_within_week_after_produce():
    g = _goal(
        life_config={
            "cadence": "weekly",
            "last_produced_at": "2026-12-20T10:00:00+00:00",
        }
    )
    assert is_period_due(g, now=datetime(2026, 12, 25, tzinfo=timezone.utc)) is False


def test_due_after_interval():
    g = _goal(
        life_config={
            "cadence": "weekly",
            "last_produced_at": "2026-12-10T10:00:00+00:00",
        }
    )
    assert is_period_due(g, now=datetime(2026, 12, 18, tzinfo=timezone.utc)) is True


def test_on_demand_never_auto():
    g = _goal(life_config={"cadence": "on_demand"})
    assert resolve_cadence(g) == "on_demand"
    assert is_period_due(g, now=datetime.now(timezone.utc) + timedelta(days=365)) is False


def test_manual_window_is_full_week_even_if_anchor_is_today():
    now = datetime(2026, 12, 28, 9, tzinfo=timezone.utc)
    g = _goal(
        created_at=now,
        life_config={
            "cadence": "weekly",
            "schedule_anchor": now.isoformat(),
            "schedule_anchor_reason": "edit",
        },
    )
    win = manual_search_window(g, now=now)
    assert win.end - win.start == timedelta(days=7)
    assert inbox_report_title(source="manual", window=win, cadence="weekly").startswith("立即报道_")


def test_weekly_title_range():
    win = PeriodWindow(
        start=datetime(2026, 12, 1, tzinfo=timezone.utc),
        end=datetime(2026, 12, 8, tzinfo=timezone.utc),
    )
    assert format_window_range_for_title(win, "weekly") == "2026.12.1-2026.12.8"
    assert inbox_report_title(source="schedule", window=win, cadence="weekly") == "周期报道_2026.12.1-2026.12.8"


def test_catchup_titles_distinct():
    g = _goal(
        created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        life_config={"cadence": "weekly", "schedule_anchor": "2026-12-01T00:00:00+00:00"},
    )
    wins = due_period_windows(g, now=datetime(2026, 12, 22, tzinfo=timezone.utc))
    assert len(wins) == 3
    titles = [inbox_report_title(source="schedule", window=w, cadence="weekly") for w in wins]
    assert titles[0] == "周期报道_2026.12.1-2026.12.8"
    assert titles[1] == "周期报道_2026.12.8-2026.12.15"
    assert titles[2] == "周期报道_2026.12.15-2026.12.22"
    assert len(set(titles)) == 3


def test_pause_keeps_last_produced_only_moves_anchor():
    g = _goal(
        life_config={
            "cadence": "weekly",
            "last_produced_at": "2026-12-01T00:00:00+00:00",
            "schedule_anchor": "2026-11-01T00:00:00+00:00",
        }
    )
    cfg = reset_schedule_anchor_on_pause(g, when=datetime(2026, 12, 25, 10, tzinfo=timezone.utc))
    assert cfg["last_produced_at"] == "2026-12-01T00:00:00+00:00"
    assert cfg["schedule_anchor"].startswith("2026-12-25")
    g2 = _goal(life_config=cfg, created_at=datetime(2026, 11, 1, tzinfo=timezone.utc))
    # 锚点取较晚者（暂停时间），故暂停后短期内不到期
    assert period_anchor(g2) >= datetime(2026, 12, 25, 10, tzinfo=timezone.utc)
    assert is_period_due(g2, now=datetime(2026, 12, 25, 12, tzinfo=timezone.utc)) is False
    assert is_period_due(g2, now=datetime(2027, 1, 1, 12, tzinfo=timezone.utc)) is True


def test_schedule_anchor_overrides_newer_created_at():
    """编辑周期时间戳早于创建时间时，应按时间戳补算，不被 created_at 盖住。"""
    g = _goal(
        created_at=datetime(2026, 12, 25, 9, 30, tzinfo=timezone.utc),
        life_config={
            "cadence": "weekly",
            "schedule_anchor": "2026-12-01T00:00:00+00:00",
        },
    )
    assert period_anchor(g) == datetime(2026, 12, 1, tzinfo=timezone.utc)
    wins = due_period_windows(g, now=datetime(2026, 12, 25, 10, tzinfo=timezone.utc))
    assert len(wins) >= 3
    assert wins[0].start == datetime(2026, 12, 1, tzinfo=timezone.utc)


def test_manual_edit_anchor_after_pause_drives_due_on_start():
    """暂停后手动改早时间戳再启动：以 edit 的 schedule_anchor 做周期判定（不被 last_produced 盖住）。"""
    g = _goal(
        created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        life_config={
            "cadence": "weekly",
            "last_produced_at": "2026-12-22T00:00:00+00:00",
            "schedule_anchor": "2026-12-01T00:00:00+00:00",
            "schedule_anchor_reason": "edit",
        },
    )
    assert period_anchor(g) == datetime(2026, 12, 1, tzinfo=timezone.utc)
    assert is_period_due(g, now=datetime(2026, 12, 25, 12, tzinfo=timezone.utc)) is True
    wins = due_period_windows(g, now=datetime(2026, 12, 25, 12, tzinfo=timezone.utc))
    assert len(wins) >= 3


def test_pause_anchor_without_edit_still_uses_max():
    """仅暂停写入的时间戳仍与 last_produced 取较晚者，避免暂停后立刻误触发补刊。"""
    g = _goal(
        life_config={
            "cadence": "weekly",
            "last_produced_at": "2026-12-22T00:00:00+00:00",
            "schedule_anchor": "2026-12-25T10:00:00+00:00",
            "schedule_anchor_reason": "pause",
        },
    )
    assert period_anchor(g) == datetime(2026, 12, 25, 10, tzinfo=timezone.utc)
    assert is_period_due(g, now=datetime(2026, 12, 25, 12, tzinfo=timezone.utc)) is False


def test_same_date_range_titles_are_duplicates():
    key = "2026.12.17-2026.12.25"
    assert _title_matches_window_range("周期报道_2026.12.17-2026.12.25", key)
    assert _title_matches_window_range("立即报道_2026.12.17-2026.12.25", key)
    assert _title_matches_window_range("周期报道_2026.12.17-2026.12.25_2", key)
    assert not _title_matches_window_range("周期报道_2026.12.17-2026.12.24", key)


def test_after_first_week_second_week_due_in_january():
    """
    周期时间戳 12.21 → 12.28 出第一周；设置不变；
    到 1.4（约 12.28+7）应只到期第二周，不再重复第一周。
    """
    # 模拟周期出刊后解除 edit（与 life_results 写入一致）
    g = _goal(
        created_at=datetime(2026, 12, 21, tzinfo=timezone.utc),
        life_config={
            "cadence": "weekly",
            "schedule_anchor": "2026-12-28T00:00:00+00:00",
            "schedule_anchor_reason": "produced",
            "last_produced_at": "2026-12-28T00:00:00+00:00",
        },
    )
    assert is_period_due(g, now=datetime(2026, 12, 28, 12, tzinfo=timezone.utc)) is False
    wins = due_period_windows(g, now=datetime(2027, 1, 4, 12, tzinfo=timezone.utc))
    assert len(wins) == 1
    assert format_window_range_for_title(wins[0], "weekly") == "2026.12.28-2027.1.4"
    # 「12.45」换算约 1.14：可补第二、第三周
    wins2 = due_period_windows(g, now=datetime(2027, 1, 14, 12, tzinfo=timezone.utc))
    assert len(wins2) == 2
    assert format_window_range_for_title(wins2[0], "weekly") == "2026.12.28-2027.1.4"
    assert format_window_range_for_title(wins2[1], "weekly") == "2027.1.4-2027.1.11"


def test_stale_produce_job_not_blocking():
    now = datetime(2026, 12, 25, 19, tzinfo=timezone.utc)
    fresh = {
        "produce_job": {
            "status": "running",
            "started_at": "2026-12-25T18:50:00+00:00",
        }
    }
    assert is_produce_job_running(fresh, now=now, stale_after_sec=1800) is True
    stale = {
        "produce_job": {
            "status": "running",
            "started_at": "2026-12-25T10:00:00+00:00",
        }
    }
    assert is_produce_job_running(stale, now=now, stale_after_sec=1800) is False
    cfg, cleared = clear_stale_produce_job(stale, now=now, stale_after_sec=1800)
    assert cleared is True
    assert cfg["produce_job"]["status"] == "failed"
