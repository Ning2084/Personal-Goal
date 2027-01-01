"""周期结果：写入收件箱。历史邮件全部保留，不按条数截断。"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from goalos.life_goals.delivery import result_kind
from goalos.db.models import GoalRow, LifeResultRow, MemoryRow
from goalos.life_goals.catalog import get_profile
from goalos.llm.deepseek import get_deepseek_client, require_deepseek_configured

ProduceSource = Literal["manual", "schedule"]
log = logging.getLogger("goalos.life_results")


def inbox_summary_line(text: str | None, *, limit: int = 160) -> str:
    """收件箱第二行。所有任务共用：一行纯文本，去掉 Markdown 和换行。"""
    raw = re.sub(r"[*_#|`]+", "", text or "")
    raw = re.sub(r"\s+", " ", raw).strip()
    return raw[:limit]


def _title_matches_window_range(title: str, range_key: str) -> bool:
    """
    同一日期范围视为已出刊：周期报道_2026.12.17-2026.12.24 与
    立即报道_…、以及历史 _2 后缀，均算重复。
    """
    t = (title or "").strip()
    if not t or not range_key:
        return False
    # 精确：前缀_区间 或 前缀_区间_数字
    pat = re.compile(
        rf"^(周期报道|立即报道)_{re.escape(range_key)}(_\d+)?$"
    )
    if pat.match(t):
        return True
    # 兜底：标题中含该区间（防止旧命名）
    return range_key in t


async def find_existing_for_window(
    session: AsyncSession,
    *,
    goal_id: str,
    window: Any,
    cadence: str,
) -> LifeResultRow | None:
    """同一 Goal 下已存在该日期范围的收件箱条目则返回（不重复生成）。"""
    from goalos.services.cadence import PeriodWindow, format_window_range_for_title

    if not isinstance(window, PeriodWindow):
        return None
    range_key = format_window_range_for_title(window, cadence)
    rows = (
        await session.execute(
            select(LifeResultRow)
            .where(LifeResultRow.goal_id == goal_id)
            .order_by(LifeResultRow.created_at.desc())
        )
    ).scalars().all()
    for row in rows:
        if _title_matches_window_range(row.title, range_key):
            return row
    return None


async def next_inbox_title(
    session: AsyncSession,
    *,
    goal_id: str,
    source: ProduceSource,
    window: Any | None = None,
    cadence: str = "weekly",
) -> str:
    """
    命名：周期报道_2026.12.1-2026.12.8（按周期窗）。
    同一日期范围不再追加 _2；调用方应先查重跳过。
    """
    from datetime import timedelta

    from goalos.services.cadence import PeriodWindow, inbox_report_title

    if isinstance(window, PeriodWindow):
        win = window
    else:
        now = datetime.now().astimezone()
        win = PeriodWindow(start=now, end=now + timedelta(days=1))

    return inbox_report_title(source=source, window=win, cadence=cadence)


async def produce_period_result(
    session: AsyncSession,
    goal: GoalRow,
    user_id: str,
    *,
    source: ProduceSource = "manual",
    window: Any | None = None,
) -> LifeResultRow | None:
    """
    产出一期结果落入收件箱。
    - schedule：应按完整周期窗检索；写入后 last_produced_at=window.end
    - manual：只检索当前这一周，不对比上期；不推进周期锚点（不影响后续自动期）
    - 同一日期范围已存在条目时跳过生成（仍推进 schedule 的 last_produced_at）
    """
    from goalos.services.cadence import (
        PeriodWindow,
        cadence_label_zh,
        manual_search_window,
        resolve_cadence,
    )

    require_deepseek_configured()
    kind = goal.kind or "news_brief"
    cadence = resolve_cadence(goal)
    try:
        profile = get_profile(kind)
        tone = profile.tone_prompt
        title_zh = profile.title_zh
    except ValueError:
        tone = "清晰、有帮助。"
        title_zh = goal.title

    win: PeriodWindow
    if isinstance(window, PeriodWindow):
        win = window
    else:
        win = manual_search_window(goal)

    existing = await find_existing_for_window(
        session, goal_id=goal.id, window=win, cadence=cadence
    )
    if existing:
        cfg = dict(goal.life_config or {})
        if source == "schedule":
            cfg["last_produced_at"] = win.end.isoformat()
            # 补刊完成后不再钉死旧 edit 锚点，否则第一周会永久「到期」
            if cfg.get("schedule_anchor_reason") == "edit":
                cfg["schedule_anchor"] = win.end.isoformat()
                cfg["schedule_anchor_reason"] = "produced"
                cfg["schedule_anchor_updated_at"] = datetime.now(timezone.utc).isoformat()
            goal.life_config = cfg
            flag_modified(goal, "life_config")
            await session.commit()
            await session.refresh(goal)
        return None

    subject = await next_inbox_title(
        session, goal_id=goal.id, source=source, window=win, cadence=cadence
    )
    # 极端并发：标题已存在则再跳过
    dup = (
        await session.execute(
            select(LifeResultRow).where(
                LifeResultRow.goal_id == goal.id,
                LifeResultRow.title == subject,
            )
        )
    ).scalar_one_or_none()
    if dup:
        cfg = dict(goal.life_config or {})
        if source == "schedule":
            cfg["last_produced_at"] = win.end.isoformat()
            if cfg.get("schedule_anchor_reason") == "edit":
                cfg["schedule_anchor"] = win.end.isoformat()
                cfg["schedule_anchor_reason"] = "produced"
                cfg["schedule_anchor_updated_at"] = datetime.now(timezone.utc).isoformat()
            goal.life_config = cfg
            flag_modified(goal, "life_config")
            await session.commit()
        return None

    held = dict(goal.life_config or {})
    if source == "schedule" and (held.get("publication_blocks") or {}).get(win.end.isoformat()):
        return None

    client = get_deepseek_client()
    cfg = dict(goal.life_config or {})
    range_note = f"检索范围：{win.label_zh()}（{win.day_span_zh()}）"
    meta: dict[str, Any] = {}

    if kind == "learn_tech":
        from goalos.life_goals.learn_pipeline import ensure_study, focus_for_today, format_checklist

        study = await ensure_study(goal, client)
        cfg["study"] = study
        today = datetime.now().astimezone().date()
        summary = f"第{study.get('current_week')}周学习重点"[:160]
        body = format_checklist(study) + "\n\n" + focus_for_today(study, today)
        meta = {"pipeline": "learn", "produce_source": source}
    elif kind == "news_brief":
        from goalos.life_goals.news_pipeline import run_news_pipeline

        summary, body, meta = await run_news_pipeline(
            goal,
            client,
            window_label=win.label_zh(),
            day_span=win.day_span_zh(),
        )
        meta = {
            **meta,
            "produce_source": source,
            "period_start": win.start.isoformat(),
            "period_end": win.end.isoformat(),
        }
        cfg["last_news_pipeline"] = meta
        if summary and range_note not in summary:
            summary = f"{summary}（{win.day_span_zh()}）"[:160]
    elif kind in ("media_reco", "novel_reco", "trip_plan", "dining_reco"):
        from goalos.life_goals.reco_pipeline import run_reco_pipeline

        summary, body, meta = await run_reco_pipeline(
            goal,
            client,
            window_label=win.label_zh(),
            day_span=win.day_span_zh(),
        )
        meta = {
            **meta,
            "produce_source": source,
            "period_start": win.start.isoformat(),
            "period_end": win.end.isoformat(),
        }
        cfg["last_reco_pipeline"] = meta
        if summary and range_note not in summary:
            summary = f"{summary}（{win.day_span_zh()}）"[:160]
    if kind in ("news_brief", "media_reco", "novel_reco"):
        from goalos.life_goals.cycle_diff import (
            diff_cycles,
            earlier_schedule_snapshots,
            format_week_compare,
            has_prior_records,
            latest_earlier_snapshot,
            shift_chapter_marks,
            remember_snapshot,
            snapshot_items,
            tighten_chapter_spacing,
            urls_of,
            write_week_compare,
        )
        from goalos.queue.redis_streams import redis_queue

        items = snapshot_items(meta if isinstance(meta, dict) else {})
        stored = [s for s in (cfg.get("cycle_snapshots") or []) if isinstance(s, dict)]
        # 只和更早的周期报道比。立即报道、以及本期就是第一期时，不写延续。
        prior = earlier_schedule_snapshots(stored, window_start=win.start) if source == "schedule" else []
        latest = latest_earlier_snapshot(prior)
        if has_prior_records(latest):
            delta = diff_cycles(latest, items)
            previous_titles = [
                str(item.get("title") or "").strip()
                for snap in latest
                for item in (snap.get("items") or [])
                if isinstance(item, dict) and str(item.get("title") or "").strip()
            ]
            current_titles = [str(item.get("title") or "").strip() for item in items if str(item.get("title") or "").strip()]
            paragraph = await write_week_compare(
                client,
                previous=previous_titles,
                current=current_titles,
                continued=list(delta.get("continued") or []),
                added=list(delta.get("added") or []),
            )
            chapter = format_week_compare(paragraph)
            if chapter:
                body = chapter + "\n" + shift_chapter_marks(body or "")
                if not summary:
                    summary = "本期写了与上周的对比"[:160]
        body = tighten_chapter_spacing(body or "")
        remember_snapshot(cfg, period=win.label_zh(), items=items, source=source)
        redis_queue.remember_urls(goal.id, urls_of(items))
    if kind not in ("news_brief", "media_reco", "novel_reco", "trip_plan", "dining_reco", "learn_tech"):
        mems = (
            await session.execute(
                select(MemoryRow)
                .where(MemoryRow.goal_id == goal.id)
                .order_by(MemoryRow.created_at.desc())
                .limit(12)
            )
        ).scalars().all()
        mem_blob = "\n".join(m.content[:300] for m in mems) or "（暂无额外记忆）"
        cadence_zh = cadence_label_zh(str(cadence))
        prefs = cfg.get("preferences") or {}
        body = await client.synthesize_with_tone(
            kind=kind,
            tone_prompt=tone,
            task_instruction=(
                f"请为本期「{title_zh}」生成可直接投递到用户收件箱的结果正文。\n"
                f"任务描述：{(goal.description or '')[:1200]}\n"
                f"用户偏好：{prefs}\n"
                f"推送周期：{cadence_zh}\n"
                f"{range_note}\n"
                "只覆盖该时间范围内的内容与变化。\n"
                f"相关记忆：\n{mem_blob}\n"
                "全文简体中文；可用一、二、三小标题；禁止 Markdown 星号加粗。"
            ),
            evidence=f"period={cadence_zh}; source={source}; window={win.label_zh()}",
        )
        raw_summary = body.strip().split("\n")[0][:200] if body.strip() else subject
        summary = (
            raw_summary.replace("**", "").replace("*", "").replace("#", "").strip() or subject
        )[:160]
        body = body.strip() or summary

    from goalos.agents.verifier import verify_life_publication
    from goalos.db.models import EventRow

    verdict = verify_life_publication(kind, body, meta if isinstance(meta, dict) else {})
    session.add(EventRow(
        goal_id=goal.id,
        kind="publication_verification",
        message=verdict.summary,
        payload={"passed": verdict.passed, "issues": verdict.issues, "kind": kind},
    ))
    if not verdict.passed:
        blocks = dict(cfg.get("publication_blocks") or {})
        blocks[win.end.isoformat()] = verdict.summary
        cfg["publication_blocks"] = blocks
        goal.life_config = cfg
        flag_modified(goal, "life_config")
        await session.commit()
        log.info("publication blocked goal=%s reason=%s", goal.id, verdict.summary)
        return None

    if source == "schedule":
        # 用户可能在检索期间关闭推送，落库前重新确认授权。
        await session.refresh(goal, with_for_update=True)
        latest = dict(goal.life_config or {})
        if goal.status != "ACTIVE" or not latest.get("delivery", {}).get("enabled") or latest.get("delivery") != cfg.get("delivery"):
            return None
        if latest.get("last_produced_at") != cfg.get("last_produced_at"):
            return None
        if latest.get("preferences") != cfg.get("preferences"):
            return None
        cfg = {**latest, **{k: cfg[k] for k in ("cycle_snapshots", "last_news_pipeline", "last_reco_pipeline") if k in cfg}}
        cfg["last_produced_at"] = win.end.isoformat()
        # 周期出刊推进后，解除 edit 钉死，后续按 last_produced 正常排第二周
        if cfg.get("schedule_anchor_reason") == "edit":
            cfg["schedule_anchor"] = win.end.isoformat()
            cfg["schedule_anchor_reason"] = "produced"
            cfg["schedule_anchor_updated_at"] = datetime.now(timezone.utc).isoformat()
    else:
        cfg["last_manual_at"] = datetime.now(timezone.utc).isoformat()
    if kind in ("news_brief", "media_reco", "novel_reco"):
        from goalos.services.task_document import sync_document
        sync_document(cfg, goal.title, body)
    goal.life_config = cfg
    flag_modified(goal, "life_config")

    row = LifeResultRow(
        user_id=user_id,
        goal_id=goal.id,
        kind=result_kind(goal) if source == "schedule" else kind,
        title=subject,
        summary=inbox_summary_line(summary),
        body=body,
    )
    session.add(row)
    await session.flush()
    from goalos.config import settings
    from goalos.memory.layers import remember_episode
    from goalos.workspace.service import WorkspaceService

    try:
        await WorkspaceService().write_isolated(goal.id, "artifacts/latest.md", body or summary or "", source="publication")
    except Exception:
        log.warning("sandbox document write failed goal=%s", goal.id, exc_info=True)
        if settings.require_stack:
            raise
        WorkspaceService().write(goal.id, "artifacts/latest.md", body or summary or "", source="publication")
    await remember_episode(session, goal, f"已出刊 {subject}：{(summary or '')[:240]}")
    await session.commit()
    await session.refresh(row)
    from goalos.services.mailer import deliver_mailbox

    await deliver_mailbox(session, user_id=user_id, goal=goal, subject=subject, text=body or summary or subject)
    return row


async def produce_due_catchup(
    session: AsyncSession,
    goal: GoalRow,
    user_id: str,
) -> list[LifeResultRow]:
    """积压多期：按各期时间窗分别检索并生成多份收件箱结果；已有同区间则跳过。"""
    from goalos.services.cadence import due_period_windows

    windows = due_period_windows(goal)
    if not windows:
        return []
    rows: list[LifeResultRow] = []
    for win in windows:
        # 每期后锚点已前进，重新 load 以免用过期 cfg
        goal = (await session.execute(select(GoalRow).where(GoalRow.id == goal.id))).scalar_one()
        row = await produce_period_result(session, goal, user_id, source="schedule", window=win)
        if row is not None:
            rows.append(row)
    return rows


async def publish_chat_inbox(
    session: AsyncSession,
    goal: GoalRow,
    user_id: str,
    brief: str,
) -> LifeResultRow:
    """按对话整理出的要求写一份收件箱结果。不读取任务表单里的城市、主题或预算。"""
    require_deepseek_configured()
    from goalos.life_goals.reco_pipeline import _format_body

    kind = goal.kind or "news_brief"
    try:
        profile = get_profile(kind)
        title_zh = profile.title_zh
        tone = profile.tone_prompt
    except ValueError:
        title_zh = goal.title or "清单"
        tone = "清晰、有帮助。"
    shape = {
        "news_brief": "第一节是事件列表，第二节写每条事件的事实、来源机构名。没有把握的网址不要写。",
        "trip_plan": "要有交通对比、按天安排、住宿。价格写区间并标明参考。",
        "dining_reco": "分性价比和味道优先两轨。人均写区间。",
        "media_reco": "按对话里的国家、题材和数量推荐，不要改回任务默认题材。",
        "novel_reco": "只给书名、作者和理由，不写正文。",
    }.get(kind, "按对话要求写完整清单。")
    client = get_deepseek_client()
    data = await client.complete_json(
        (
            "只输出一个 JSON 对象。简体中文。\n"
            f"你在写「{title_zh}」，语气：{tone}\n"
            f"{shape}\n"
            "唯一事实来源是用户给出的「对话要求」。不要补充任务里另存的城市、主题、人数或预算。\n"
            "禁止「尚无」「不清楚」「需要确认」。\n"
            '{"summary":"一句话","sections":[{"title":"","detail":"","items":[{"name":"","why":"","note":""}]}]}'
        ),
        f"对话要求：\n{brief[:4000]}",
        temperature=0.4,
        max_tokens=4096,
    )
    data = data if isinstance(data, dict) else {}
    summary, body = _format_body(data)
    now = datetime.now().astimezone()
    title = f"{title_zh}_{now.strftime('%Y.%m.%d_%H.%M')}"
    row = LifeResultRow(
        user_id=user_id,
        goal_id=goal.id,
        kind=kind,
        title=title,
        summary=inbox_summary_line(summary or brief[:80]),
        body=body,
    )
    session.add(row)
    await session.flush()
    await session.commit()
    await session.refresh(row)
    from goalos.services.mailer import deliver_mailbox

    await deliver_mailbox(session, user_id=user_id, goal=goal, subject=title, text=body or summary or title)
    return row
