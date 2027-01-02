"""Goal 专属长期对话：经 DeepSeek，历史落库，带任务语气与 Memory。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from goalos.db.models import ApprovalRow, ChatMessageRow, EventRow, GoalRow, LifeResultRow, TaskRow
from goalos.life_goals.catalog import get_profile
from goalos.llm.deepseek import get_deepseek_client, require_deepseek_configured
from goalos.schemas.enums import ApprovalStatus, GoalKind, GoalStatus
from goalos.observability.quality import record_context, track_request
from goalos.observability.execution import ModelError, stage, trace_id, operation, steps, record_usage


async def list_messages(session: AsyncSession, goal_id: str, limit: int = 200) -> list[ChatMessageRow]:
    """返回最近 limit 条，按时间从早到晚。退出登录或关闭页面后仍从数据库读出。"""
    rows = (
        await session.execute(
            select(ChatMessageRow)
            .where(ChatMessageRow.goal_id == goal_id)
            .order_by(ChatMessageRow.created_at.desc(), ChatMessageRow.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    return list(reversed(rows))


async def clear_messages(session: AsyncSession, goal_id: str) -> int:
    """删除该任务下全部对话消息，返回删除条数。"""
    from sqlalchemy import delete

    rows = (
        await session.execute(select(ChatMessageRow.id).where(ChatMessageRow.goal_id == goal_id))
    ).all()
    n = len(rows)
    if n:
        await session.execute(delete(ChatMessageRow).where(ChatMessageRow.goal_id == goal_id))
        await session.commit()
    return n


_LIFE_KINDS = {
    GoalKind.NEWS_BRIEF.value,
    GoalKind.MEDIA_RECO.value,
    GoalKind.NOVEL_RECO.value,
    GoalKind.TRIP_PLAN.value,
    GoalKind.DINING_RECO.value,
    "news_brief",
    "news",
    "media_reco",
    "novel_reco",
    "trip_plan",
    "dining_reco",
    "learn_tech",
}

_KIND_ANSWER = {
    "news_brief": "按用户指定的地域和主题直接写新闻要点。没有把握的网址不要编造，来源写媒体或机构名。",
    "news": "按用户指定的地域和主题直接写新闻要点。没有把握的网址不要编造，来源写媒体或机构名。",
    "media_reco": "按用户本轮指定的国家、题材、年份和数量直接推荐影视。用户说题材不限就不要再用任务默认题材收窄。",
    "novel_reco": "按用户本轮指定的题材、篇幅、语言和数量直接推荐书目，只给书名作者和理由，不写正文。",
    "trip_plan": "按用户本轮的出发城市、抵达城市、精确到小时的出发与返程时间、人数直接给行程与交通对比。价格写区间并标明参考。",
    "dining_reco": "按用户本轮的地点、人数、餐次直接给性价比和味道优先两套饭馆建议。人均写区间。",
    "learn_tech": "按用户手写的目标和周数，对照已生成的每周要完成的一件事，说明今天该做哪一步，以及怎样算达到本周核对。",
}

_INBOX_REFUSAL = ("未覆盖", "无法据此", "没有可用信息", "因此无法", "无法给出")

_PRODUCE_VERBS = ("生成", "出刊", "重写", "重新出", "再出", "写一份", "做一份", "出一份")
_PRODUCE_OBJECTS = ("方案", "清单", "报告", "本期", "行程", "推荐", "出刊")
_PRODUCE_PHRASES = ("生成方案", "重新生成", "生成本期", "生成报告", "生成清单", "生成行程", "生成推荐", "出刊")
_QUESTION_MARKS = ("怎么", "如何", "什么是", "在哪", "为什么")


def wants_chat_produce(text: str) -> bool:
    """会话里要求生成清单或报告。询问按钮用法不算。"""
    t = (text or "").strip()
    if not t or any(q in t for q in _QUESTION_MARKS):
        return False
    if any(p in t for p in _PRODUCE_PHRASES):
        return True
    return any(v in t for v in _PRODUCE_VERBS) and any(o in t for o in _PRODUCE_OBJECTS)


def declines_chat_produce(text: str) -> bool:
    t = text or ""
    return any(x in t for x in ("先别", "不用生成", "取消生成", "先不生成", "算了"))


CHAT_REQUIRED: dict[str, tuple[str, ...]] = {
    "news_brief": ("报道主题",),
    "news": ("报道主题",),
    "media_reco": ("影视类型",),
    "novel_reco": ("小说题材",),
    "trip_plan": ("出发地", "抵达地", "出发时间", "返回时间", "人数", "预算"),
    "dining_reco": ("地点", "人数", "餐次"),
}


def missing_chat_facts(kind: str, facts: dict | None) -> list[str]:
    """对话里没写清的必要项。时间、人数、预算必须带数字，不能只写「同样安排」。"""
    data = facts if isinstance(facts, dict) else {}
    missing: list[str] = []
    for key in CHAT_REQUIRED.get(str(kind or "").lower(), ()):
        value = str(data.get(key) or "").strip()
        needs_number = key in ("出发时间", "返回时间", "人数", "预算")
        if not value or (needs_number and not any(ch.isdigit() for ch in value)):
            missing.append(key)
    return missing


def _is_life_task(kind_raw: str) -> bool:
    return str(kind_raw or "").lower() in _LIFE_KINDS


def _looks_like_inbox_refusal(text: str) -> bool:
    t = text or ""
    return any(m in t for m in _INBOX_REFUSAL)


_AGENT_JARGON = (
    "RUNNING",
    "READY",
    "进度为 0",
    "进度为0",
    "子任务",
    "工具调用",
    "采集并核验",
    "点「启动」",
    "点“启动”",
    "Agent",
    "审批",
)


def _looks_like_agent_jargon(text: str) -> bool:
    t = text or ""
    hits = sum(1 for m in _AGENT_JARGON if m in t)
    return hits >= 2


async def _load_inbox_rows(session: AsyncSession, goal_id: str, *, limit: int = 3) -> list[LifeResultRow]:
    return list(
        (
            await session.execute(
                select(LifeResultRow)
                .where(LifeResultRow.goal_id == goal_id, LifeResultRow.kind != "email_only")
                .order_by(LifeResultRow.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )


def _inbox_blob_from_rows(rows: list[LifeResultRow]) -> str:
    parts: list[str] = []
    for r in rows:
        body = (r.body or "").strip()
        if len(body) > 3500:
            body = body[:3500] + "…"
        parts.append(
            f"### {r.title}\n"
            f"摘要：{(r.summary or '')[:300]}\n"
            f"正文：\n{body or '（无正文）'}"
        )
    return "\n\n".join(parts)


def _filter_news_history(history: list[ChatMessageRow]) -> list[ChatMessageRow]:
    """丢掉旧版 Agent 状态口吻的助手回复，避免多轮继续复读。"""
    out: list[ChatMessageRow] = []
    for m in history:
        text = m.content or ""
        if m.role == "assistant" and (
            _looks_like_agent_jargon(text)
            or _looks_like_inbox_refusal(text)
            or "需要你确认" in text
            or "正在生成本期" in text
            or "请在对话下方选择" in text
        ):
            continue
        out.append(m)
    return out


def _should_collect_official(history: list[ChatMessageRow], user_text: str) -> bool:
    if wants_chat_produce(user_text):
        return True
    if declines_chat_produce(user_text):
        return False
    for m in reversed(history):
        if m.role != "assistant":
            continue
        meta = m.metadata_json if isinstance(m.metadata_json, dict) else {}
        return meta.get("kind") == "produce_clarify"
    return False


def _chat_transcript(history: list[ChatMessageRow]) -> str:
    lines: list[str] = []
    for m in _filter_news_history(history)[-16:]:
        if m.role not in ("user", "assistant"):
            continue
        lines.append(f"{'用户' if m.role == 'user' else '助手'}：{(m.content or '')[:800]}")
    return "\n".join(lines)


async def _collect_official_produce(
    session: AsyncSession,
    goal: GoalRow,
    kind: str,
    history: list[ChatMessageRow],
) -> ChatMessageRow | None:
    """要生成任务清单时：只根据对话补齐必要信息，齐了才请用户允许写入收件箱。"""
    required = "、".join(CHAT_REQUIRED.get(kind, ()))
    client = get_deepseek_client()
    data = await client.complete_json(
        (
            "只根据下面的对话提取用户要生成的清单要求。不要使用任何任务表单、默认城市或默认主题。\n"
            "用户如果说「同样时间」「按前面说的」，只能引用对话里已经出现的原句；对话里没有的数字不要编。\n"
            f"这一类必须分项填写：{required}。没有就留空字符串。\n"
            "如果用户这轮其实是在分析、比较或追问，不是在要一份任务清单，mode 写 chat。\n"
            '返回 JSON：{"mode":"produce或chat","facts":{"字段名":"值或空"},"brief":"只用 facts 里非空内容写成的一段要求"}'
        ),
        _chat_transcript(history),
        temperature=0.1,
        max_tokens=800,
    )
    data = data if isinstance(data, dict) else {}
    explicit = wants_chat_produce(history[-1].content if history else "")
    if not explicit and str(data.get("mode") or "") == "chat":
        return None
    facts = data.get("facts") if isinstance(data.get("facts"), dict) else {}
    missing = missing_chat_facts(kind, facts)
    if missing:
        ask = "写入收件箱前还需要对话里写清：" + "、".join(missing) + "。请直接补充，不要沿用任务里另存的设定。"
        row = ChatMessageRow(
            goal_id=goal.id,
            role="assistant",
            content=ask,
            metadata_json={"kind": "produce_clarify", "missing": missing},
        )
        session.add(row)
        return row

    brief = str(data.get("brief") or "").strip()
    if not brief:
        brief = "；".join(f"{k}：{facts.get(k)}" for k in CHAT_REQUIRED.get(kind, ()) if facts.get(k))
    pending = (
        await session.execute(
            select(ApprovalRow).where(
                ApprovalRow.goal_id == goal.id,
                ApprovalRow.status == ApprovalStatus.PENDING.value,
                ApprovalRow.tool_name == "life.produce",
            )
        )
    ).scalars().all()
    existing = next((r for r in pending if str((r.arguments or {}).get("approval_source") or "") == "chat"), None)
    payload = {
        "approval_source": "chat",
        "action": "produce",
        "destination": "inbox",
        "brief": brief[:2000],
        "facts": {k: str(facts.get(k) or "") for k in CHAT_REQUIRED.get(kind, ())},
    }
    if existing is None:
        existing = ApprovalRow(
            goal_id=goal.id,
            tool_name="life.produce",
            arguments=payload,
            risk_level="medium",
            reason="按对话内容生成清单并写入收件箱。不使用任务里保存的城市、主题或预算。",
            status=ApprovalStatus.PENDING.value,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        )
        session.add(existing)
        await session.flush()
        session.add(
            EventRow(
                goal_id=goal.id,
                kind="approval_requested",
                message="会话请求按对话生成收件箱清单",
                payload={"approval_id": existing.id},
            )
        )
    else:
        existing.arguments = payload
        existing.reason = "按对话内容生成清单并写入收件箱。不使用任务里保存的城市、主题或预算。"
        flag_modified(existing, "arguments")
    row = ChatMessageRow(
        goal_id=goal.id,
        role="assistant",
        content="对话里的必要信息已经齐了。请在下方允许或拒绝。允许后按这些内容写入收件箱，不使用任务里保存的设定。\n" + brief,
        metadata_json={"kind": "produce_approval", "approval_id": existing.id},
    )
    session.add(row)
    return row


def _session_names(goal: GoalRow) -> dict[str, str]:
    raw = (goal.life_config or {}).get("sessions")
    names: dict[str, str] = {}
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and item.get("id"):
                names[str(item["id"])] = str(item.get("title") or "会话")
    return names


def _bind_session(row: ChatMessageRow, session_id: str | None) -> None:
    if not session_id:
        return
    meta = dict(row.metadata_json or {})
    meta["session_id"] = session_id
    row.metadata_json = meta


async def _stream_completion(client: Any, messages: list[dict[str, str]], *, temperature: float, max_tokens: int):
    with operation("model.chat", "正在生成回复", kind="generation", model=client.model) as out:
        resp = await client.client.chat.completions.create(
            model=client.model, messages=messages, temperature=temperature, max_tokens=max_tokens,
            stream=True, stream_options={"include_usage": True}, extra_body={"thinking": {"type": "disabled"}},
        )
        completed = False
        async with resp:
            async for chunk in resp:
                record_usage(out, chunk)
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                if choice.finish_reason == "stop":
                    completed = True
                if choice.delta.content:
                    yield choice.delta.content
        if not completed:
            raise ModelError("incomplete stream")


async def _hold_for_required(goal: GoalRow) -> None:
    """必要信息还没确认时停下推进，等用户选完再继续。"""
    goal.status = GoalStatus.WAITING_USER.value
    cfg = dict(goal.life_config or {})
    cfg.pop("execution_error", None)
    if goal.kind == "learn_tech":
        cfg["study_job"] = {"status": "held", "reason": "waiting for required fields"}
    temporal = dict(cfg.get("temporal") or {})
    wid = temporal.get("workflow_id")
    if wid:
        try:
            from goalos.services.temporal_client import terminate_goal_workflow

            await terminate_goal_workflow(str(wid), reason="waiting for required fields")
        except Exception:
            pass
        temporal["workflow_id"] = None
        temporal["stop_reason"] = "waiting for required fields"
        cfg["temporal"] = temporal
    goal.life_config = cfg
    flag_modified(goal, "life_config")


_EMPTY_REPLY = "（模型未返回内容）"


async def _drop_placeholder_reply(session: AsyncSession, goal_id: str) -> None:
    """上一次空回复或追问气泡换成同一次生成，不另起一条。"""
    rows = await list_messages(session, goal_id, limit=8)
    if not rows:
        return
    last = rows[-1]
    if last.role != "assistant":
        return
    kind = str((last.metadata_json or {}).get("kind") or "")
    text = (last.content or "").strip()
    if text != _EMPTY_REPLY and kind != "param_interrupt":
        return
    await session.delete(last)
    await session.flush()


_MARKER_LEADS = {
    "goal": "帮我建立一个长期目标：",
    "plan": "把这个目标拆成可执行的计划。",
}


def _without_marker_lead(text: str) -> str:
    """标记只作标签，不留在用户原文里。"""
    raw = text or ""
    head, sep, rest = raw.partition("\n")
    if sep and head.strip() in _MARKER_LEADS.values():
        return rest.strip()
    return raw.strip()


@track_request
async def chat(
    session: AsyncSession,
    goal: GoalRow,
    user_text: str,
    session_id: str | None = None,
    on_delta: Any = None,
    confirm: str | None = None,
    confirm_question: str | None = None,
    marker: str | None = None,
    answers: list[dict[str, str]] | None = None,
) -> ChatMessageRow:
    require_deepseek_configured()
    kind_raw = goal.kind or (goal.life_config or {}).get("kind") or GoalKind.NEWS_BRIEF.value
    is_project = bool((goal.life_config or {}).get("is_project"))
    session_names = _session_names(goal)
    try:
        profile = get_profile(kind_raw)
        tone = profile.tone_prompt
        ns = profile.memory_namespace
    except ValueError:
        tone = "清晰、有帮助。"
        ns = None

    from goalos.life_goals.clarify import holds_generation

    confirmed = (confirm or "").strip()
    clean_text = _without_marker_lead(user_text)
    delivery = (goal.life_config or {}).get("delivery") or {}
    if delivery.get("pending") and not confirmed and not answers:
        from goalos.life_goals.delivery import configure_delivery
        decision = clean_text.strip("。！! ").lower()
        if decision not in {"启动", "不启动", "是", "好", "好的", "是的", "开启", "需要", "yes", "否", "不", "不需要", "不用", "no"}:
            raise ValueError("请先回答是否推送，或在下方选择发送渠道")
        yes = decision not in {"不启动", "否", "不", "不需要", "不用", "no"}
        configure_delivery(goal, yes)
        await session.commit()
        return ChatMessageRow(id=trace_id(), created_at=datetime.now(timezone.utc), goal_id=goal.id,
                              role="assistant", content="", metadata_json={"kind": "delivery", "stage": goal.life_config["delivery"]["stage"]})
    if not confirmed and not answers and goal.clarifying_questions:
        # 普通文本也只能回答当前问题，首轮原始请求不能误作答案。
        previous = await list_messages(session, goal.id, limit=1)
        if previous and user_text.strip() != (goal.description or "").strip():
            confirmed = clean_text.strip()
            confirm_question = goal.clarifying_questions[0]
    previous_error = (goal.life_config or {}).get("execution_error")
    retry_document = bool(previous_error and not (goal.life_config or {}).get("document") and not goal.clarifying_questions)
    if not confirmed and not answers and not retry_document:
        meta: dict[str, Any] = {}
        if marker in _MARKER_LEADS:
            meta["marker"] = marker
        elif user_text.strip() != clean_text:
            for key, lead in _MARKER_LEADS.items():
                if user_text.strip().startswith(lead):
                    meta["marker"] = key
                    break
        user_row = ChatMessageRow(goal_id=goal.id, role="user", content=clean_text or user_text.strip(), metadata_json=meta)
        _bind_session(user_row, session_id)
        session.add(user_row)
        await session.flush()

    history = await list_messages(session, goal.id, limit=40)
    pairs: list[tuple[str, str]] = []
    if answers:
        pairs = [(str(item.get("question") or ""), str(item.get("value") or "")) for item in answers]
    elif confirmed:
        pairs = [(confirm_question or "", confirmed)]
    if pairs or confirmed:
        await _drop_placeholder_reply(session, goal.id)
        if pairs:
            from goalos.life_goals.interrupts import apply_interrupt_answers

            await session.refresh(goal, with_for_update=True)
            with operation("request_user_input.resume", "记录已确认的条件") as result:
                apply_interrupt_answers(goal, pairs)
                from goalos.memory.layers import remember_preferences
                await remember_preferences(session, goal)
                result["remaining"] = len(goal.clarifying_questions)
                if not goal.clarifying_questions:
                    for task in (await session.execute(select(TaskRow).where(
                        TaskRow.goal_id == goal.id, TaskRow.status == "WAITING_USER"
                    ))).scalars():
                        task.status = "READY"
            await session.flush()
        history = await list_messages(session, goal.id, limit=40)
    if (goal.kind or "") in {"news_brief", "media_reco", "novel_reco", "trip_plan", "dining_reco", "learn_tech"} and not (goal.life_config or {}).get("interrupts_ready"):
        from goalos.life_goals.interrupts import ensure_learn_interrupts

        await ensure_learn_interrupts(goal, get_deepseek_client())
        await session.flush()
    cfg = dict(goal.life_config or {})
    if (not is_project and cfg.get("document") and not pairs and not goal.clarifying_questions
            and not cfg.get("pending_revision") and "收件箱" not in clean_text):
        from goalos.life_goals.harness import decide, dispatch

        decision = await decide(get_deepseek_client(), goal.kind, clean_text, cfg.get("preferences"), revision=True)
        if decision.tool_name != "answer_chat" and goal.kind == "learn_tech" and int(decision.preferences.get("week_count") or 0) < (cfg.get("study") or {}).get("current_week", 1):
            raise ValueError("新周期不能短于已推进到的周次")
        if decision.tool_name != "answer_chat":
            dispatch(goal, decision, revision=clean_text)
            goal.life_config = {**goal.life_config, "intake_steps": steps(), "intake_trace": trace_id()}
    if holds_generation(list(goal.clarifying_questions or [])):
        from goalos.life_goals.clarify import recommend_for

        with operation("request_user_input.wait", "等待你确认下一项"):
            await _hold_for_required(goal)
        question = str(goal.clarifying_questions[0])
        stored_options = []
        for item in (goal.life_config or {}).get("interrupts") or []:
            if item.get("question") == question and item.get("options"):
                stored_options = list(item["options"])
                break
        option = stored_options[0] if stored_options else recommend_for(question, f"{_without_marker_lead(goal.description or '')}\n{clean_text}")
        held = ChatMessageRow(
            goal_id=goal.id,
            role="assistant",
            content="",
            metadata_json={"kind": "param_interrupt", "question": question, "options": stored_options or [option]},
        )
        _bind_session(held, session_id)
        held.id = "interrupt_" + goal.id
        held.metadata_json = {**held.metadata_json, "trace_id": trace_id()}
        held.created_at = datetime.now(timezone.utc)
        await session.commit()
        return held
    if pairs:
        # 最后一项已经写入。后面的清单生成若失败，不能把这一项滚回去再问一次。
        await session.commit()
    kind_key_early = str(kind_raw or "").lower()
    client = get_deepseek_client()
    cfg = dict(goal.life_config or {})
    revision = cfg.get("pending_revision", "")
    if not is_project and _is_life_task(kind_key_early) and (pairs or not cfg.get("document") or revision):
        from goalos.services.task_document import generate_document
        from goalos.life_goals.delivery import plan_copy
        if revision:
            if cfg.get("auto_title") and cfg.get("pending_title"):
                goal.title = cfg["pending_title"]
            copy = plan_copy(goal)
            if copy and cfg.get("delivery"):
                cfg["delivery"] = {**cfg["delivery"], "ask": copy[0], "summary": copy[1]}
                goal.life_config = cfg
        with operation("task.compose", "根据已确认的条件编排内容", kind="chain") as result:
            reply = await generate_document(session, goal, client, revision=revision)
            news = (goal.life_config or {}).get("last_news_pipeline") or {}
            if kind_key_early == "news_brief" and news.get("passed") == 0:
                result["limited"] = "no_verified_news"
                result["summary"] = "仅提供来源索引" if news.get("article_candidates") else "未找到可核验的来源"
            else:
                result["summary"] = f"已生成 {len(reply)} 字"
        stage("生成文档")
        if on_delta:
            await on_delta(reply)
        return await save_reply(session, goal, reply, client, session_id, on_delta, user_text, document=True)
    if "收件箱" in clean_text and (not confirmed) and (not is_project) and _is_life_task(kind_key_early) and _should_collect_official(history, clean_text):
        official = await _collect_official_produce(session, goal, kind_key_early, history)
        if official is not None:
            _bind_session(official, session_id)
            await session.commit()
            await session.refresh(official)
            return official

    from goalos.memory.layers import RECALL_LAYERS, note_working
    from goalos.memory.service import MemoryService
    await note_working(session, goal, clean_text)
    with operation("memory.search", "查找任务相关记忆", kind="retriever") as result:
        candidates = await MemoryService(session).search(
            goal.id, clean_text, layers=list(RECALL_LAYERS), limit=12, namespace=ns,
        )
        candidates = [m for m in candidates if m.source != "life_goal_bootstrap"]
        result["summary"] = f"选取 {min(len(candidates), 5)} 条"
    mem_rows = candidates[:5]
    record_context(clean_text, [m.content[:200] for m in candidates])
    stage("记忆检索")
    mem_lines = "\n".join(f"- {m.content[:200]}" for m in mem_rows) or "（暂无记忆）"

    prefs = (goal.life_config or {}).get("preferences") or {}
    region = str(prefs.get("region") or "未确认")
    topics = prefs.get("topics")
    if isinstance(topics, list):
        topics_s = "、".join(str(x) for x in topics if x and x != "其他") or "（未设）"
    else:
        topics_s = str(topics or "（未设）")

    kind_key = str(kind_raw or "").lower()
    if _is_life_task(kind_key):
        inbox_rows = await _load_inbox_rows(session, goal.id)
        inbox_blob = _inbox_blob_from_rows(inbox_rows) if inbox_rows else "（收件箱暂无已出刊内容）"
        title_zh = "生活任务"
        try:
            title_zh = get_profile(kind_key).title_zh
        except ValueError:
            pass
        shape = _KIND_ANSWER.get(kind_key, "按用户本轮要求直接作答。")
        system = (
            f"你是 GoalOS「{title_zh}」对话助手。\n"
            f"任务标题：{goal.title}\n"
            f"任务默认偏好（仅当用户没另外指定时使用）：地域={region}；主题={topics_s}；偏好={prefs}\n"
            f"语气：{tone}\n"
            f"任务描述：{_without_marker_lead(goal.description or '')[:800]}\n"
            f"当前文档：{((goal.life_config or {}).get('document') or {}).get('body', '')[:6000]}\n"
            f"相关记忆：\n{mem_lines}\n\n"
            f"===== 已出刊内容（仅供参考，不是回答范围）=====\n{inbox_blob}\n=====\n\n"
            "不复述用户确认项，不向用户提问确认或询问订阅。\n硬性规则：\n"
            "1. 用户本轮要求优先。对方指定了新的国家、题材、年份、数量、地点或日期时，必须按这个要求直接给出结果。\n"
            f"2. 本类写法：{shape}\n"
            "3. 禁止回复「收件箱未覆盖」「无法据此」「没有可用信息所以不能推荐」。收件箱没有，就按本轮要求新写。\n"
            "4. 禁止提及进度、子任务、READY、RUNNING、工具失败、审批、Agent。\n"
            "5. 简体中文；少用 Markdown 星号与井号。忽略历史里拒绝作答的旧回复。\n"
            "6. 用户只是在分析、比较或追问时，把回答写在这条对话里，并按他这句话里的地点和主题，不要改用任务里保存的城市或题材。\n"
        )
        history = _filter_news_history(history)
        history = history[-12:]
    else:
        from goalos.db.models import ApprovalRow
        from goalos.schemas.enums import ApprovalStatus

        tasks = (
            await session.execute(select(TaskRow).where(TaskRow.goal_id == goal.id).limit(20))
        ).scalars().all()
        task_lines = "\n".join(f"- [{t.status}] {t.title}" for t in tasks) or "（暂无子任务）"
        pending_appr = (
            await session.execute(
                select(ApprovalRow)
                .where(
                    ApprovalRow.goal_id == goal.id,
                    ApprovalRow.status == ApprovalStatus.PENDING.value,
                )
                .order_by(ApprovalRow.created_at.desc())
                .limit(5)
            )
        ).scalars().all()
        recent_appr = (
            await session.execute(
                select(ApprovalRow)
                .where(
                    ApprovalRow.goal_id == goal.id,
                    ApprovalRow.status != ApprovalStatus.PENDING.value,
                )
                .order_by(ApprovalRow.created_at.desc())
                .limit(5)
            )
        ).scalars().all()
        pending_lines = (
            "\n".join(f"- 待批：{a.tool_name} / {(a.reason or '')[:120]}" for a in pending_appr)
            or "（无）"
        )
        recent_lines = (
            "\n".join(f"- {a.status}：{a.tool_name} / {(a.reason or '')[:100]}" for a in recent_appr)
            or "（无）"
        )
        open_items = "\n".join(f"- {x}" for x in (goal.open_items or [])[-8:]) or "（无）"
        system = (
            f"你是 GoalOS 任务助手，绑定在用户的大任务上，支持长期对话与细化调整建议。\n"
            f"任务类型={kind_raw}；标题={goal.title}\n"
            f"语气约束：{tone}\n"
            f"任务描述：{_without_marker_lead(goal.description)[:1500]}\n"
            f"当前进度={goal.progress}；状态={goal.status}\n"
            f"子任务列表：\n{task_lines}\n"
            f"相关记忆：\n{mem_lines}\n"
            f"待处理审批：\n{pending_lines}\n"
            f"最近审批结论：\n{recent_lines}\n"
            f"待办/拒绝记录：\n{open_items}\n"
            "回答用中文。可建议如何调整偏好/子任务；需要执行 Agent 跑批时，提示用户点「启动」。"
            "若用户拒绝过某工具，不要建议原样重试，应给出替代方案。"
            "不要编造未提供的新闻、价格或预订结果。"
            "对话历史已持久保存在本任务下，关闭电脑后仍可继续。"
        )

    if is_project:
        current = session_names.get(session_id or "", "当前会话")
        system += (
            f"\n这是项目「{goal.title}」中的会话。文件夹里的每个会话都服务于这同一个任务，上下文共享。"
            f"当前会话是「{current}」。其他会话的原话会标出来源；回答写给当前会话，并沿用已经确认的事实和决定。"
        )

    messages_for_model: list[dict[str, str]] = [{"role": "system", "content": system}]
    for m in history[-30:]:
        if m.role in ("user", "assistant"):
            text = _without_marker_lead(m.content)[:4000]
            if is_project and session_id:
                origin = str((m.metadata_json or {}).get("session_id") or "")
                if origin and origin != session_id:
                    text = f"（来自会话「{session_names.get(origin, '其他会话')}」）{text}"
            messages_for_model.append({"role": m.role, "content": text})

    stage("模型生成")
    parts: list[str] = []
    async for piece in _stream_completion(client, messages_for_model, temperature=0.35, max_tokens=2048):
        parts.append(piece)
        if on_delta is not None:
            await on_delta(piece)
    reply = "".join(parts).strip()
    if not reply:
        resp = await client.client.chat.completions.create(
            model=client.model,
            messages=messages_for_model,
            temperature=0.35,
            max_tokens=2048,
        )
        reply = (resp.choices[0].message.content or "").strip()
        if reply and on_delta is not None:
            await on_delta(reply)
    if not reply:
        raise RuntimeError("模型没有返回正文，请重试")
    if _is_life_task(kind_key) and (_looks_like_agent_jargon(reply) or _looks_like_inbox_refusal(reply)):
        retry = await client.client.chat.completions.create(
            model=client.model,
            messages=[
                *messages_for_model,
                {"role": "assistant", "content": reply[:1500]},
                {
                    "role": "user",
                    "content": "上一条拒绝了。请按我的原要求直接给出具体结果，不要提收件箱有没有覆盖。",
                },
            ],
            temperature=0.4,
            max_tokens=2048,
        )
        retried = (retry.choices[0].message.content or "").strip()
        if retried and not _looks_like_inbox_refusal(retried):
            reply = retried

    return await save_reply(session, goal, reply, client, session_id, on_delta, user_text, document=False)


async def save_reply(session, goal, reply, client, session_id, on_delta, user_text, *, document):
    from goalos.life_goals.delivery import offer_delivery

    if (goal.life_config or {}).get("execution_error") or (goal.life_config or {}).get("pending_revision"):
        goal.life_config = {k:v for k,v in goal.life_config.items() if k not in ("execution_error", "pending_revision", "pending_title")}
    if document:
        offer_delivery(goal)
    stage("保存回复")
    asst_meta: dict[str, Any] = {"model": client.model, "provider": "deepseek", "trace_id": trace_id()}
    if session_id:
        asst_meta["session_id"] = session_id
    asst = ChatMessageRow(
        goal_id=goal.id,
        role="assistant",
        content=reply,
        metadata_json=asst_meta,
    )
    session.add(asst)
    session.add(
        EventRow(
            goal_id=goal.id,
            kind="chat",
            message="user chat turn",
            payload={"chars": len(user_text)},
        )
    )
    with operation("document.save" if document else "chat.save", "同步任务文档" if document else "保存回复"):
        await session.flush()
    asst.metadata_json = {**asst_meta, "steps": steps()}
    await session.commit()
    await session.refresh(asst)
    return asst


async def refine(
    session: AsyncSession,
    goal: GoalRow,
    instruction: str,
    *,
    create_subtask: bool = True,
    update_description: bool = False,
) -> dict[str, Any]:
    require_deepseek_configured()
    kind_raw = goal.kind or (goal.life_config or {}).get("kind") or "news_brief"
    try:
        profile = get_profile(kind_raw)
        tone = profile.tone_prompt
    except ValueError:
        tone = "清晰务实。"

    client = get_deepseek_client()
    data = await client.complete_json(
        (
            "你把用户对大任务的细化调整解析为 JSON。"
            f"任务类型={kind_raw}。语气：{tone}\n"
            "返回键：summary(string 中文确认), "
            "preference_updates(object 可写入 life_config.preferences), "
            "open_item(string|null 未完成事项), "
            "subtask_title(string|null), subtask_description(string|null), "
            "description_append(string|null 追加到目标描述)。"
        ),
        f"当前描述：{goal.description}\n当前 life_config：{goal.life_config}\n用户调整：{instruction}",
    )

    applied: dict[str, Any] = {}
    cfg = dict(goal.life_config or {})
    prefs = dict(cfg.get("preferences") or {})
    updates = data.get("preference_updates") if isinstance(data.get("preference_updates"), dict) else {}
    if updates:
        prefs.update(updates)
        cfg["preferences"] = prefs
        goal.life_config = cfg
        applied["preferences"] = updates

    open_item = data.get("open_item")
    if isinstance(open_item, str) and open_item.strip():
        items = list(goal.open_items or [])
        items.append(open_item.strip())
        goal.open_items = items
        applied["open_item"] = open_item.strip()

    append = data.get("description_append")
    if update_description and isinstance(append, str) and append.strip():
        goal.description = f"{goal.description.rstrip()}\n\n[调整] {append.strip()}"
        applied["description_append"] = append.strip()

    subtask_row = None
    title = data.get("subtask_title")
    if create_subtask and isinstance(title, str) and title.strip():
        subtask_row = TaskRow(
            goal_id=goal.id,
            title=title.strip()[:200],
            description=(data.get("subtask_description") or instruction)[:2000],
            status="READY",
            priority=5,
            required_agent="goal_manager",
            required_tools=["memory.write"],
            acceptance_criteria=["用户确认的细化已落实或已记录"],
            risk_level="low",
            idempotency_key="approval:chat",
        )
        session.add(subtask_row)
        applied["subtask_title"] = subtask_row.title

    summary = data.get("summary") if isinstance(data.get("summary"), str) else "已记录你的调整。"
    # 写入对话与记忆
    session.add(ChatMessageRow(goal_id=goal.id, role="user", content=f"[细化调整] {instruction}"))
    session.add(
        ChatMessageRow(
            goal_id=goal.id,
            role="assistant",
            content=summary,
            metadata_json={"kind": "refine", "applied": applied},
        )
    )
    from goalos.memory.service import MemoryService

    mem = MemoryService(session)
    await mem.write(
        goal.id,
        "episodic",
        f"用户细化调整：{instruction}\n结果：{summary}",
        source="refine",
        importance=0.7,
        namespace=(goal.life_config or {}).get("memory_namespace"),
        metadata={"applied": applied},
    )
    await session.commit()
    if subtask_row:
        await session.refresh(subtask_row)
    await session.refresh(goal)
    return {"summary": summary, "applied": applied, "subtask": subtask_row, "goal": goal}
