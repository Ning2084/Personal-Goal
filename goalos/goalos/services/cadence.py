"""按周期时间戳 / 上次出刊 + cadence 判定是否到期自动出刊。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from goalos.db.models import GoalRow

# 周期间隔（秒）
CADENCE_SECONDS: dict[str, int] = {
    "weekly": 7 * 86400,
    "biweekly": 14 * 86400,
    "monthly": 30 * 86400,
    "bimonthly": 60 * 86400,
    "quarterly": 90 * 86400,
    "semiannual": 180 * 86400,
}

CADENCE_ZH: dict[str, str] = {
    "weekly": "每周",
    "biweekly": "每两周",
    "monthly": "每月",
    "bimonthly": "每两月",
    "quarterly": "每季度",
    "semiannual": "每半年",
    "event": "按事件",
    "on_demand": "按需",
    "weekday_lunch": "工作日午餐",
    "daily": "每天",
}

# 按「日」展示区间的周期（收件箱标题用 2026.12.1-2026.12.8）
DAY_RANGE_CADENCES = frozenset(
    {"weekly", "biweekly", "monthly", "bimonthly", "quarterly", "semiannual"}
)

# 多期积压时单次最多补发期数
MAX_CATCHUP_WINDOWS = 12


@dataclass(frozen=True)
class PeriodWindow:
    """一期检索/出刊的时间窗 [start, end)。"""

    start: datetime
    end: datetime

    def label_zh(self) -> str:
        s = self.start.astimezone().strftime("%Y-%m-%d %H:%M")
        e = self.end.astimezone().strftime("%Y-%m-%d %H:%M")
        return f"{s} ~ {e}"

    def day_span_zh(self) -> str:
        sd = self.start.astimezone().strftime("%Y-%m-%d")
        ed = self.end.astimezone().strftime("%Y-%m-%d")
        if sd == ed:
            return f"{sd}（当日周期窗 {self.start.astimezone().strftime('%H:%M')}–{self.end.astimezone().strftime('%H:%M')}）"
        return f"{sd} 至 {ed}"


def resolve_cadence(goal: GoalRow) -> str:
    cfg = goal.life_config or {}
    raw = cfg.get("cadence")
    if not raw:
        prefs = cfg.get("preferences") or {}
        raw = prefs.get("cadence")
    return str(raw or "weekly")


def cadence_interval(cadence: str) -> timedelta | None:
    custom = re.fullmatch(r"每(\d{1,3})(天|周|个月)", str(cadence))
    if custom and int(custom[1]):
        return timedelta(days=int(custom[1]) * {"天": 1, "周": 7, "个月": 30}[custom[2]])
    sec = 86400 if cadence == "daily" else CADENCE_SECONDS.get(str(cadence).lower())
    if sec is None:
        return None
    return timedelta(seconds=sec)


def cadence_interval_days(cadence: str) -> int | None:
    td = cadence_interval(cadence)
    if td is None:
        return None
    return max(0, int(td.total_seconds() // 86400))


def cadence_label_zh(cadence: str) -> str:
    return CADENCE_ZH.get(str(cadence), str(cadence))


def _as_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _parse_dt(raw: Any) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return _as_aware(raw)
    if isinstance(raw, str) and raw.strip():
        s = raw.strip().replace("Z", "+00:00")
        # 支持 2026.12.16 / 2026-12-16
        dotted = re.fullmatch(r"(\d{4})\.(\d{1,2})\.(\d{1,2})", s)
        if dotted:
            y, m, d = map(int, dotted.groups())
            return datetime(y, m, d, tzinfo=timezone.utc)
        try:
            if len(s) == 10 and s[4] == "-" and s[7] == "-":
                return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
            return _as_aware(datetime.fromisoformat(s))
        except ValueError:
            return None
    return None


def normalize_schedule_anchor_input(raw: str | None) -> str | None:
    """编辑页提交的年月日 → ISO；非法则 None。"""
    if raw is None:
        return None
    dt = _parse_dt(str(raw).strip())
    if not dt:
        return None
    return dt.isoformat()


def format_ymd(dt: datetime) -> str:
    """展示用年月日：2026.12.1（月日不补零）。"""
    local = dt.astimezone()
    return f"{local.year}.{local.month}.{local.day}"


def format_window_range_for_title(window: PeriodWindow, cadence: str) -> str:
    """
    收件箱第一行区间：
    - 周/月等：2026.12.1-2026.12.8（起点～下一期起点日）
    - 短周期：2026.12.25.16:00-2026.12.25.16:05
    """
    start = window.start.astimezone()
    end = window.end.astimezone()

    if str(cadence).lower() in DAY_RANGE_CADENCES:
        return f"{format_ymd(start)}-{format_ymd(end)}"

    def hm(d: datetime) -> str:
        return f"{d.year}.{d.month}.{d.day}.{d.hour:02d}:{d.minute:02d}"

    return f"{hm(start)}-{hm(end)}"


def inbox_report_title(*, source: str, window: PeriodWindow, cadence: str) -> str:
    prefix = "立即报道" if source == "manual" else "周期报道"
    return f"{prefix}_{format_window_range_for_title(window, cadence)}"


def schedule_anchor_dt(goal: GoalRow) -> datetime | None:
    cfg = goal.life_config or {}
    return _parse_dt(cfg.get("schedule_anchor"))


def schedule_anchor_ymd_display(goal: GoalRow) -> str:
    """编辑页只读展示：优先周期时间戳，否则创建日。"""
    a = schedule_anchor_dt(goal) or last_produced_at(goal) or _as_aware(goal.created_at)
    if not a:
        return "—"
    return format_ymd(a)


def last_produced_at(goal: GoalRow) -> datetime | None:
    cfg = goal.life_config or {}
    return _parse_dt(cfg.get("last_produced_at"))


def period_anchor(goal: GoalRow) -> datetime:
    """
    周期判定锚点（创建时间不参与覆盖已设置的周期时间戳）：
    - 用户手动编辑 schedule_anchor（reason=edit）→ 以编辑值为准（可早于 last_produced 以触发补刊）
    - 有 last_produced_at 与 schedule_anchor（暂停等）→ 取较晚者
    - 仅有 last_produced_at → 用它
    - 仅有 schedule_anchor → 用它
    - 都没有 → created_at
    """
    cfg = goal.life_config or {}
    lp = last_produced_at(goal)
    sa = schedule_anchor_dt(goal)
    created = _as_aware(goal.created_at) or datetime.now(timezone.utc)
    reason = str(cfg.get("schedule_anchor_reason") or "")
    if sa and reason == "edit":
        return sa
    if lp and sa:
        return max(lp, sa)
    if lp:
        return lp
    if sa:
        return sa
    return created


def ensure_schedule_anchor(goal: GoalRow) -> dict[str, Any]:
    """创建时若无锚点，用创建时间写入 schedule_anchor（保留完整 ISO，展示取年月日）。"""
    cfg = dict(goal.life_config or {})
    if cfg.get("schedule_anchor"):
        return cfg
    created = _as_aware(goal.created_at) or datetime.now(timezone.utc)
    cfg["schedule_anchor"] = created.isoformat()
    return cfg


def reset_schedule_anchor_on_pause(goal: GoalRow, *, when: datetime | None = None) -> dict[str, Any]:
    """
    暂停：仅更新周期时间戳为当前；不改动 last_produced_at（出刊记录保留）。
    新一轮出刊时间由较晚的 schedule_anchor / last_produced_at 决定。
    """
    cfg = dict(goal.life_config or {})
    ts = _as_aware(when) or datetime.now(timezone.utc)
    cfg["schedule_anchor"] = ts.isoformat()
    cfg["schedule_anchor_updated_at"] = ts.isoformat()
    cfg["schedule_anchor_reason"] = "pause"
    return cfg


def is_period_due(goal: GoalRow, *, now: datetime | None = None) -> bool:
    return bool(due_period_windows(goal, now=now, max_n=1))


def due_period_windows(
    goal: GoalRow,
    *,
    now: datetime | None = None,
    max_n: int = MAX_CATCHUP_WINDOWS,
) -> list[PeriodWindow]:
    if getattr(goal, "kind", "") in {"learn_tech", "dining_reco", "trip_plan"}:
        return []
    cadence = resolve_cadence(goal)
    interval = cadence_interval(cadence)
    if interval is None or interval.total_seconds() <= 0:
        return []
    now_aware = _as_aware(now) or datetime.now(timezone.utc)
    cursor = period_anchor(goal)
    out: list[PeriodWindow] = []
    limit = max(1, min(int(max_n), MAX_CATCHUP_WINDOWS))
    while len(out) < limit:
        end = cursor + interval
        if end > now_aware:
            break
        out.append(PeriodWindow(start=cursor, end=end))
        cursor = end
    return out


def manual_search_window(goal: GoalRow, *, now: datetime | None = None) -> PeriodWindow:
    """手动生成只覆盖当前这一周（按任务周期长度回看），不用周期锚点把窗口截成当天。"""
    now_aware = _as_aware(now) or datetime.now(timezone.utc)
    interval = cadence_interval(resolve_cadence(goal)) or timedelta(days=7)
    return PeriodWindow(start=now_aware - interval, end=now_aware)


def mark_produced(goal: GoalRow, *, when: datetime | None = None) -> dict[str, Any]:
    cfg = dict(goal.life_config or {})
    ts = _as_aware(when) or datetime.now(timezone.utc)
    cfg["last_produced_at"] = ts.isoformat()
    return cfg


# 出刊后台任务：超过此时长仍为 running 视为中断（重启/崩溃），允许重试
PRODUCE_JOB_STALE_SECONDS = 30 * 60


def is_produce_job_running(
    cfg: dict[str, Any] | None,
    *,
    now: datetime | None = None,
    stale_after_sec: int = PRODUCE_JOB_STALE_SECONDS,
) -> bool:
    """True = 确有进行中的出刊；超时 running 视为已失效。"""
    job = cfg.get("produce_job") if isinstance(cfg, dict) and isinstance(cfg.get("produce_job"), dict) else {}
    if job.get("status") != "running":
        return False
    started = _parse_dt(job.get("started_at"))
    now_aware = _as_aware(now) or datetime.now(timezone.utc)
    if started is None:
        return True
    return (now_aware - started).total_seconds() <= max(60, int(stale_after_sec))


def clear_stale_produce_job(
    cfg: dict[str, Any] | None,
    *,
    now: datetime | None = None,
    stale_after_sec: int = PRODUCE_JOB_STALE_SECONDS,
) -> tuple[dict[str, Any], bool]:
    """若 produce_job 卡在 running 超时，改写为 failed。返回 (cfg, cleared)。"""
    out = dict(cfg or {})
    if is_produce_job_running(out, now=now, stale_after_sec=stale_after_sec):
        return out, False
    job = out.get("produce_job") if isinstance(out.get("produce_job"), dict) else {}
    if job.get("status") != "running":
        return out, False
    ts = (_as_aware(now) or datetime.now(timezone.utc)).isoformat()
    out["produce_job"] = {
        **job,
        "status": "failed",
        "finished_at": ts,
        "error": "生成超时或服务中断，未完成投递；可再次生成。",
    }
    return out, True


def mark_produce_job_interrupted(
    cfg: dict[str, Any] | None,
    *,
    reason: str = "服务重启，生成中断；可再次生成。",
) -> tuple[dict[str, Any], bool]:
    """进程启动时：凡仍为 running 的出刊任务一律标为失败（后台任务已丢失）。"""
    out = dict(cfg or {})
    job = out.get("produce_job") if isinstance(out.get("produce_job"), dict) else {}
    if job.get("status") != "running":
        return out, False
    out["produce_job"] = {
        **job,
        "status": "failed",
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "error": reason[:500],
    }
    return out, True
