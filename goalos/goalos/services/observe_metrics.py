"""第 20.3 节指标。能从库里算出的给数值，测不到的标为未采集，不用 0 冒充。"""

from __future__ import annotations

import time
from collections import Counter
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from goalos.config import settings
from goalos.db.models import (
    ApprovalRow,
    EventRow,
    GoalRow,
    MemoryRow,
    RunRow,
    TaskRow,
    ToolCallRow,
)
from goalos.queue.redis_streams import STREAM_TASK_READY, STREAM_TASK_RETRY
from goalos.schemas.enums import ApprovalStatus, GoalStatus, TaskStatus

# 与 Personal_Goal_Harness.md 20.3 一一对应
METRIC_SPECS: list[tuple[str, str]] = [
    ("任务", "Goal 完成率"),
    ("任务", "Task 成功率"),
    ("任务", "Task 平均重试次数"),
    ("任务", "Task 平均完成时间"),
    ("任务", "阻塞比例"),
    ("任务", "人工介入比例"),
    ("任务", "自动完成比例"),
    ("Agent", "Agent Loop 平均步数"),
    ("Agent", "每步 Token 消耗"),
    ("Agent", "工具选择准确率"),
    ("Agent", "任务重规划次数"),
    ("Agent", "无效行动比例"),
    ("Agent", "Verifier 通过率"),
    ("工具", "工具成功率"),
    ("工具", "工具错误率"),
    ("工具", "工具平均延迟"),
    ("工具", "审批触发次数"),
    ("工具", "策略拒绝次数"),
    ("工具", "重复执行次数"),
    ("工具", "幂等命中次数"),
    ("记忆", "记忆命中率"),
    ("记忆", "记忆检索准确率"),
    ("记忆", "记忆冲突率"),
    ("记忆", "记忆重复率"),
    ("记忆", "用户删除记忆次数"),
    ("记忆", "程序记忆复用成功率"),
    ("系统", "Worker 崩溃恢复率"),
    ("系统", "Task 恢复成功率"),
    ("系统", "事件延迟"),
    ("系统", "Redis 队列积压"),
    ("系统", "PostgreSQL 查询延迟"),
    ("系统", "Sandbox 启动时间"),
    ("系统", "Sandbox 资源使用量"),
]


def _item(
    group: str,
    label: str,
    *,
    available: bool,
    value: str | None = None,
    detail: str = "",
) -> dict[str, Any]:
    return {
        "group": group,
        "label": label,
        "available": available,
        "value": value if available else "未采集",
        "detail": detail,
    }


def _pct(n: int, d: int) -> str | None:
    if d <= 0:
        return None
    return f"{round(100 * n / d, 1)}%"


def _seconds(a: datetime | None, b: datetime | None) -> float | None:
    if not a or not b:
        return None
    if a.tzinfo is None:
        a = a.replace(tzinfo=timezone.utc)
    if b.tzinfo is None:
        b = b.replace(tzinfo=timezone.utc)
    return max(0.0, (b - a).total_seconds())


def _queue_backlog() -> int | None:
    if not settings.redis_enabled:
        return None
    try:
        from goalos.queue import redis_queue

        client = redis_queue.connect()
        if not client:
            return None
        return int(client.xlen(STREAM_TASK_READY) or 0) + int(client.xlen(STREAM_TASK_RETRY) or 0)
    except Exception:
        return None


async def collect_metrics(session: AsyncSession, user_id: str) -> dict[str, Any]:
    started = time.perf_counter()
    goals = (await session.execute(select(GoalRow).options(load_only(GoalRow.id, GoalRow.title, GoalRow.status, GoalRow.tokens_used)).where(GoalRow.user_id == user_id))).scalars().all()
    goal_ids = [g.id for g in goals]
    titles = {g.id: g.title for g in goals}

    tasks: list[TaskRow] = []
    runs: list[RunRow] = []
    tools: list[ToolCallRow] = []
    approvals: list[ApprovalRow] = []
    events: list[EventRow] = []
    memories: list[MemoryRow] = []
    if goal_ids:
        tasks = list((await session.execute(select(TaskRow).where(TaskRow.goal_id.in_(goal_ids)))).scalars().all())
        runs = list(
            (
                await session.execute(
                    select(RunRow).where(RunRow.goal_id.in_(goal_ids)).order_by(RunRow.created_at.desc()).limit(40)
                )
            ).scalars().all()
        )
        tools = list(
            (
                await session.execute(
                    select(ToolCallRow).where(ToolCallRow.goal_id.in_(goal_ids)).order_by(ToolCallRow.created_at.desc()).limit(400)
                )
            ).scalars().all()
        )
        approvals = list(
            (await session.execute(select(ApprovalRow).where(ApprovalRow.goal_id.in_(goal_ids)))).scalars().all()
        )
        events = list(
            (
                await session.execute(
                    select(EventRow).where(EventRow.goal_id.in_(goal_ids)).order_by(EventRow.created_at.desc()).limit(800)
                )
            ).scalars().all()
        )
        memories = list(
            (await session.execute(select(MemoryRow).options(load_only(MemoryRow.content)).where(MemoryRow.goal_id.in_(goal_ids)))).scalars().all()
        )
    query_ms = int((time.perf_counter() - started) * 1000)

    goal_done = sum(1 for g in goals if g.status == GoalStatus.COMPLETED.value)
    task_done = [t for t in tasks if t.status == TaskStatus.SUCCEEDED.value]
    task_terminal = [
        t
        for t in tasks
        if t.status
        in (
            TaskStatus.SUCCEEDED.value,
            TaskStatus.FAILED.value,
            TaskStatus.CANCELLED.value,
            TaskStatus.SKIPPED.value,
            TaskStatus.BLOCKED.value,
        )
    ]
    blocked = sum(1 for t in tasks if t.status == TaskStatus.BLOCKED.value)
    retried = [t for t in tasks if (t.retry_count or 0) > 0]
    retried_ok = [t for t in retried if t.status == TaskStatus.SUCCEEDED.value]
    approved_task_ids = {a.task_id for a in approvals if a.task_id and a.status in (
        ApprovalStatus.APPROVED.value,
        ApprovalStatus.EDITED_AND_APPROVED.value,
    )}
    auto_done = sum(1 for t in task_done if t.id not in approved_task_ids)
    human_tasks = sum(1 for t in tasks if t.id in {a.task_id for a in approvals if a.task_id})

    durations = [s for t in task_done if (s := _seconds(t.created_at, t.updated_at)) is not None]
    step_counts = [len(r.steps or []) for r in runs if r.steps]
    token_sum = sum(int(g.tokens_used or 0) for g in goals)
    step_sum = sum(step_counts)
    replan_n = sum(1 for e in events if e.kind == "replan")
    verifications = [e for e in events if e.kind == "publication_verification"]
    verify_pass = sum(1 for e in verifications if (e.payload or {}).get("passed") is True)
    deny_n = sum(1 for e in events if e.kind == "policy_deny")
    idem_n = sum(1 for e in events if e.kind == "idempotent_hit")

    tool_ok = sum(1 for t in tools if t.status == "ok")
    tool_err = sum(1 for t in tools if t.status != "ok")
    latencies = []
    for t in tools:
        raw = (t.result or {}).get("duration_ms")
        if isinstance(raw, (int, float)):
            latencies.append(float(raw))
    dup = 0
    seen: Counter[str] = Counter()
    for t in tools:
        key = f"{t.goal_id}|{t.tool_name}|{t.arguments}"
        seen[key] += 1
    dup = sum(c - 1 for c in seen.values() if c > 1)

    contents = [((m.content or "").strip()) for m in memories if (m.content or "").strip()]
    mem_dup = len(contents) - len(set(contents)) if contents else 0

    by_label: dict[str, dict[str, Any]] = {}

    def put(label: str, item: dict[str, Any]) -> None:
        by_label[label] = item

    g_rate = _pct(goal_done, len(goals))
    put("Goal 完成率", _item("任务", "Goal 完成率", available=g_rate is not None, value=g_rate, detail=f"{goal_done}/{len(goals)} 个任务为已完成"))
    t_rate = _pct(len(task_done), len(task_terminal))
    put("Task 成功率", _item("任务", "Task 成功率", available=t_rate is not None, value=t_rate, detail=f"终态子任务 {len(task_done)}/{len(task_terminal)} 成功"))
    put(
        "Task 平均重试次数",
        _item(
            "任务",
            "Task 平均重试次数",
            available=bool(tasks),
            value=f"{round(sum(t.retry_count or 0 for t in tasks) / len(tasks), 2)}" if tasks else None,
            detail=f"共 {len(tasks)} 个子任务",
        ),
    )
    put(
        "Task 平均完成时间",
        _item(
            "任务",
            "Task 平均完成时间",
            available=bool(durations),
            value=f"{round(sum(durations) / len(durations) / 60, 1)} 分钟" if durations else None,
            detail="成功子任务从创建到更新",
        ),
    )
    b_rate = _pct(blocked, len(tasks))
    put("阻塞比例", _item("任务", "阻塞比例", available=b_rate is not None, value=b_rate, detail=f"{blocked}/{len(tasks)}"))
    h_rate = _pct(human_tasks, len(tasks)) if tasks else (_pct(len(approvals), len(approvals) + len(tools)) if (approvals or tools) else None)
    put(
        "人工介入比例",
        _item(
            "任务",
            "人工介入比例",
            available=h_rate is not None,
            value=h_rate,
            detail=f"出现过审批的子任务 {human_tasks}；审批单 {len(approvals)}",
        ),
    )
    a_rate = _pct(auto_done, len(task_done))
    put("自动完成比例", _item("任务", "自动完成比例", available=a_rate is not None, value=a_rate, detail=f"成功且未绑定已同意审批的子任务 {auto_done}/{len(task_done)}"))

    put(
        "Agent Loop 平均步数",
        _item(
            "Agent",
            "Agent Loop 平均步数",
            available=bool(step_counts),
            value=f"{round(sum(step_counts) / len(step_counts), 1)}" if step_counts else None,
            detail=f"{len(step_counts)} 次运行有步骤记录",
        ),
    )
    put(
        "每步 Token 消耗",
        _item(
            "Agent",
            "每步 Token 消耗",
            available=step_sum > 0,
            value=f"{round(token_sum / step_sum)}" if step_sum else None,
            detail="运行时按每步固定记账，不是模型供应商账单",
        ),
    )
    put("工具选择准确率", _item("Agent", "工具选择准确率", available=False, detail="没有人工标注的正确工具，无法计算准确率"))
    put("任务重规划次数", _item("Agent", "任务重规划次数", available=True, value=str(replan_n), detail="事件 kind=replan"))
    put("无效行动比例", _item("Agent", "无效行动比例", available=False, detail="没有对每一步是否有效的判定记录"))
    put("Verifier 通过率", _item(
        "Agent", "Verifier 通过率",
        available=bool(verifications),
        value=_pct(verify_pass, len(verifications)) if verifications else None,
        detail=f"出刊核验 {verify_pass}/{len(verifications)}",
    ))

    ok_rate = _pct(tool_ok, len(tools))
    err_rate = _pct(tool_err, len(tools))
    put("工具成功率", _item("工具", "工具成功率", available=ok_rate is not None, value=ok_rate, detail=f"{tool_ok}/{len(tools)}"))
    put("工具错误率", _item("工具", "工具错误率", available=err_rate is not None, value=err_rate, detail=f"{tool_err}/{len(tools)}"))
    put(
        "工具平均延迟",
        _item(
            "工具",
            "工具平均延迟",
            available=bool(latencies),
            value=f"{round(sum(latencies) / len(latencies))} ms" if latencies else None,
            detail="只统计带 duration_ms 的调用",
        ),
    )
    put("审批触发次数", _item("工具", "审批触发次数", available=True, value=str(len(approvals)), detail=f"待处理 {sum(1 for a in approvals if a.status == ApprovalStatus.PENDING.value)}"))
    put("策略拒绝次数", _item("工具", "策略拒绝次数", available=True, value=str(deny_n), detail="事件 kind=policy_deny"))
    put("重复执行次数", _item("工具", "重复执行次数", available=True, value=str(dup), detail="同一任务、同一工具、同一参数的额外调用"))
    put("幂等命中次数", _item("工具", "幂等命中次数", available=True, value=str(idem_n), detail="事件 kind=idempotent_hit"))

    put("记忆命中率", _item("记忆", "记忆命中率", available=False, detail="检索时没有记录命中或未命中"))
    put("记忆检索准确率", _item("记忆", "记忆检索准确率", available=False, detail="没有检索结果的正确性标注"))
    put("记忆冲突率", _item("记忆", "记忆冲突率", available=False, detail="没有冲突检测"))
    mem_dup_rate = _pct(mem_dup, len(contents))
    put(
        "记忆重复率",
        _item(
            "记忆",
            "记忆重复率",
            available=mem_dup_rate is not None,
            value=mem_dup_rate,
            detail=f"相同正文 {mem_dup}/{len(contents)}",
        ),
    )
    put("用户删除记忆次数", _item("记忆", "用户删除记忆次数", available=False, detail="没有删除记忆的记录"))
    put("程序记忆复用成功率", _item("记忆", "程序记忆复用成功率", available=False, detail="没有把成功流程拿来复用的记录"))

    put("Worker 崩溃恢复率", _item("系统", "Worker 崩溃恢复率", available=False, detail="没有崩溃与恢复事件"))
    rec = _pct(len(retried_ok), len(retried))
    put(
        "Task 恢复成功率",
        _item(
            "系统",
            "Task 恢复成功率",
            available=rec is not None,
            value=rec,
            detail=f"重试过且最终成功 {len(retried_ok)}/{len(retried)}",
        ),
    )
    put("事件延迟", _item("系统", "事件延迟", available=False, detail="事件只有写入时间，没有消费时间"))
    backlog = _queue_backlog()
    put(
        "Redis 队列积压",
        _item(
            "系统",
            "Redis 队列积压",
            available=backlog is not None,
            value=str(backlog) if backlog is not None else None,
            detail="task_ready 与 task_retry 的消息条数",
        ),
    )
    put("PostgreSQL 查询延迟", _item("系统", "PostgreSQL 查询延迟", available=True, value=f"{query_ms} ms", detail="本次汇总查询耗时"))
    put("Sandbox 启动时间", _item("系统", "Sandbox 启动时间", available=False, detail="沙箱启动没有单独计时"))
    put("Sandbox 资源使用量", _item("系统", "Sandbox 资源使用量", available=False, detail="没有采集容器 CPU 或内存"))

    trace_rows = [e for e in events if e.kind == "request_trace"]
    samples = [e.payload for e in trace_rows]
    quality = []
    for group, key, label, detail in (
        ("RAG 检索", "hit", "Top-K 命中率", "前 K 条至少有一条相关的请求比例"),
        ("RAG 检索", "recall", "召回率", "命中数 / 候选池相关数，排除无相关项请求"),
        ("RAG 检索", "precision", "精确率", "相关数 / 实际返回条数"),
        ("RAG 检索", "mrr", "平均倒数排名 MRR", "首条相关结果的排名倒数，未命中记 0"),
        ("RAG 生成", "faithfulness", "忠实度", "有上下文依据的陈述占比"),
        ("RAG 生成", "relevance", "答案相关性", "回答与问题的匹配度"),
        ("RAG 生成", "context_accuracy", "上下文准确度", "准确且支持答案的上下文比例"),
        ("Agent", "correct", "工具调用准确率", "实际工具符合子任务指定工具的比例"),
        ("Agent", "success", "任务执行成功率", "已成功或失败的子任务，暂无子任务时按对话生成结果"),
        ("Agent", "ttft", "首 Token 延迟 TTFT", "流式请求至首段可见正文，含生成前等待"),
        ("Agent", "cpu", "资源利用率", "请求期间 API 进程 CPU 时间 / 全部逻辑核可用时间"),
    ):
        values = [p["scores"][key] for p in samples if key in (p.get("scores") or {})]
        if key == "correct":
            values = [int(e.payload["correct"]) for e in events if e.kind == "tool_eval"]
        if key == "success":
            values = [int(t.status == "SUCCEEDED") for t in tasks if t.status in {"SUCCEEDED", "FAILED"}]
            if not values:
                values = [int(p["status"] == "ok") for p in samples if p["status"] in {"ok", "failed", "limited"}]
        if key in {"ttft", "cpu"}:
            values = [p[key] for p in samples if p.get(key) is not None]
        avg = sum(values) / len(values) if values else None
        quality.append(dict(group=group, label=label, detail=detail, value=avg, n=len(values), key=key))
    metrics = [by_label[label] for _group, label in METRIC_SPECS]

    return {
        "langfuse": {
            "enabled": bool(settings.langfuse_enabled and settings.langfuse_public_key),
            "host": settings.langfuse_host,
        },
        "metrics": metrics,
        "quality": quality,
        "requests": [{"goal": titles[e.goal_id], "at": e.created_at.isoformat(), **e.payload} for e in trace_rows[:60]]
        + [{"trace_id": r.checkpoint["trace_id"], "goal": titles[r.goal_id], "at": r.created_at.isoformat(),
            "status": r.status, "stages": [{"name": str(step.get("action") or "Agent")} for step in r.steps if isinstance(step, dict)]}
           for r in runs if (r.checkpoint or {}).get("trace_id")],
        "agent_runs": [
            {
                "id": r.id,
                "goal_id": r.goal_id,
                "goal_title": titles.get(r.goal_id) or r.goal_id,
                "agent_name": r.agent_name,
                "status": r.status,
                "steps": len(r.steps or []),
                "error": r.error,
                "at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in runs[:12]
        ],
        "tool_uses": [
            {
                "id": t.id,
                "goal_id": t.goal_id,
                "goal_title": titles.get(t.goal_id) or t.goal_id,
                "tool_name": t.tool_name,
                "status": t.status,
                "duration_ms": (t.result or {}).get("duration_ms"),
                "at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in tools[:20]
        ],
        "series": [],
        "headline": {"title": "本地请求与运行", "source": "local", "points": _day_counts([r.created_at.isoformat() for r in [*trace_rows, *runs]])},
        "radar": _radar(by_label),
        "bars": _bars(by_label),
    }


def _day_counts(stamps: list[str]) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    for stamp in stamps:
        day = str(stamp)[:10]
        if len(day) == 10:
            counts[day] += 1
    return [{"t": day, "v": float(counts[day])} for day in sorted(counts)][-14:]


def _ratio_of(value: str | None) -> float | None:
    if not value or value == "未采集":
        return None
    pct = value.replace("%", "").strip()
    try:
        number = float(pct.split()[0])
    except ValueError:
        return None
    if "%" in value or number > 1:
        number = number / 100
    if number < 0 or number > 1:
        return None
    return number


def _radar(by_label: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """文档 26 章里当前库能算出来的比例，合成一张图。测不到的不放进去。"""
    wanted = (
        ("Goal 完成率", "完成率"),
        ("Task 成功率", "成功率"),
        ("工具成功率", "工具"),
        ("工具错误率", "出错"),
        ("阻塞比例", "阻塞"),
        ("人工介入比例", "人工"),
        ("自动完成比例", "自动"),
        ("Verifier 通过率", "核验"),
        ("Task 恢复成功率", "恢复"),
        ("记忆命中率", "记忆"),
        ("记忆重复率", "记忆重复"),
    )
    points = []
    for label, short in wanted:
        item = by_label.get(label) or {}
        if not item.get("available"):
            continue
        ratio = _ratio_of(str(item.get("value") or ""))
        if ratio is None:
            continue
        points.append({"label": short, "ratio": ratio})
    return points


def _number_of(value: str | None) -> float | None:
    if not value or value == "未采集":
        return None
    try:
        return float(str(value).replace("%", " ").replace(",", "").split()[0])
    except ValueError:
        return None


def _bars(by_label: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """把能读出数字、但不是比例的评测项收成一张柱图。测不到的不占一行。"""
    wanted = (
        ("Agent Loop 平均步数", "步数"),
        ("每步 Token 消耗", "Token"),
        ("Task 平均重试次数", "重试"),
        ("Task 平均完成时间", "耗时"),
        ("任务重规划次数", "重规划"),
        ("审批触发次数", "审批"),
        ("策略拒绝次数", "拒绝"),
        ("重复执行次数", "重复"),
        ("幂等命中次数", "幂等"),
        ("工具平均延迟", "延迟"),
        ("PostgreSQL 查询延迟", "查询"),
        ("Redis 队列积压", "队列"),
    )
    points = []
    for label, short in wanted:
        item = by_label.get(label) or {}
        if not item.get("available"):
            continue
        number = _number_of(str(item.get("value") or ""))
        if number is None:
            continue
        points.append({"label": short, "value": number})
    return points
