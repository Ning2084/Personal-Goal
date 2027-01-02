"""Bounded tool surface for personal-task intake. Tools cannot grant delivery permissions."""
from __future__ import annotations

import json
import re

from goalos.life_goals.interrupts import FIELDS, intake_prompt, prepare_items
from goalos.observability.execution import ModelError, operation
from goalos.schemas.models import GoalParsed

ASK = "request_user_input"
READY = "prepare_task"


def task_tools(kind: str) -> list[dict]:
    keys = FIELDS[kind].split() if kind else sorted(set(" ".join(FIELDS.values()).split()))
    string = {"type": "string"}
    common = {
        "title": {"type": "string", "description": "简短任务名，不含提问"},
        "facts": {"type": "object", "properties": {k: string for k in keys},
                  "additionalProperties": False, "description": "仅原文明示的新事实，多项用顿号分隔"},
        "deadline": string,
        "background": string,
        "acceptance_criteria": {"type": "array", "items": string},
    }
    option = {"type": "object", "required": ["value"], "properties": {
        "value": string, "title": string, "detail": string, "recommended": {"type": "boolean"}}}
    item = {"type": "object", "required": ["key", "question", "options"], "properties": {
        "key": {"type": "string", "enum": keys}, "question": string,
        "options": {"type": "array", "minItems": 2, "maxItems": 4, "items": option}}}

    def tool(name, description, **fields):
        return {"type": "function", "function": {
            "name": name, "description": description,
            "parameters": {"type": "object", "properties": {**common, **fields},
                           "required": ["title", "facts", *fields], "additionalProperties": False}}}

    return [
        tool(ASK, "关键信息缺失且会影响结果时调用。一次提交所有问题，运行时逐项暂停并收集答案。",
             items={"type": "array", "items": item, "minItems": 1, "maxItems": len(keys)}),
        tool(READY, "现有信息足以完成本次请求时调用，直接交给对应任务执行器，不提问。"),
    ]


def input_tool(kind=""):
    """Background agents already have a task. Only collect its missing fields."""
    fn = task_tools(kind)[0]["function"]
    schema = fn["parameters"]
    schema["properties"] = {"items": schema["properties"]["items"], "task_id": {"type": "string"}}
    schema["required"] = ["items"]
    return {"type": "function", "function": fn}


def decode_facts(raw, kind):
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            facts = json.loads(raw)
        except json.JSONDecodeError:
            pairs = re.split(r"[、,，;；]\s*(?=[a-z_]+\s*[:：])", raw.strip())
            facts = {}
            for pair in pairs:
                key, sep, value = re.split(r"\s*([:：])\s*", pair, maxsplit=1)
                if key not in FIELDS[kind].split() or not value or key in facts:
                    raise ModelError("bad facts")
                facts[key] = value
        if isinstance(facts, dict):
            return facts
    raise ModelError("facts must be an object")


async def decide(client, kind, text, known=None, *, revision=False) -> GoalParsed:
    known = dict(known or {})
    prompt = intake_prompt(kind, known) + """
facts 必须是 JSON 对象，例如 {"topics":"人工智能产业","cadence":"每周"}，没有已知条件时填 {}。禁止把对象写为字符串。
问题尽量简短，每项优先给两个选项，只有首项给出不超过18字的理由。不要复述用户的确认要求作为标题。"""
    tools = task_tools(kind)
    if revision:
        tools.append({"type": "function", "function": {
            "name": "answer_chat", "description": "只回答用户对已有内容的追问，不改变文档或偏好。",
            "parameters": {"type": "object", "properties": {}}}})
        prompt = prompt.replace("request_user_input 或 prepare_task", "request_user_input、prepare_task 或 answer_chat")
        prompt += "\n用户正在跟进已有文档。只问问题时调用 answer_chat。需要修订时沿用历史值，facts 只放明确变更。title 写修订后完整的新主题，不能包含操作指令。仅在无法执行修改时才提问。"
    for attempt in range(2):
        try:
            call_id, name, args = await client.select_tool(prompt, text, tools)
            if revision and name == "answer_chat":
                return GoalParsed(title="", description=text, tool_name=name, tool_call_id=call_id)
            args["facts"] = decode_facts(args.get("facts"), kind)
            if name not in (READY, ASK):
                raise ModelError("invalid task call")
            if (name == READY and "items" in args) or (name == ASK and not isinstance(args.get("items"), list)):
                raise ModelError("tool signature mismatch")
            existing = dict(known)
            if revision:
                for key in args["facts"]:
                    existing.pop("language" if key == "content_language" else key, None)
            prefs, items = prepare_items(kind, text, existing, args)
            if name == ASK and (not items or len(items) != len(args["items"])):
                raise ModelError("invalid or duplicate question")
            if not call_id or not isinstance(call_id, str):
                raise ModelError("missing call id")
            return GoalParsed(title=args.get("title") or text.strip()[:36], description=text,
                              facts=args["facts"], items=items, tool_call_id=call_id, tool_name=name,
                              preferences=prefs, deadline=args.get("deadline") or None,
                              background=args.get("background") or None,
                              acceptance_criteria=args.get("acceptance_criteria") or [])
        except (ModelError, ValueError, TypeError) as exc:
            if attempt:
                raise ModelError("invalid task tool input") from exc
            prompt += "\n上次参数格式错误。facts 必须是对象，不能是字符串。仅调用一个工具，不重复已有条件。每题至少两个不同的合法值。"
    raise ModelError("task routing failed")


def dispatch(goal, parsed: GoalParsed, *, revision=None):
    """Persist the selected call and its continuation. Only actual tool arguments may create a pause."""
    from goalos.schemas.enums import GoalStatus

    cfg = dict(goal.life_config or {})
    items = parsed.items if parsed.tool_name == ASK else []
    prefs = dict(parsed.preferences)
    if parsed.tool_name not in (ASK, READY):
        raise ModelError("cannot dispatch unknown tool")
    if revision:
        prefs["revision"] = revision[:500]
        cfg["pending_revision"] = revision[:500]
        title = parsed.title.strip()
        if cfg.get("auto_title") and title and title != revision.strip() and goal.kind != "learn_tech":
            cfg["pending_title"] = title[:60]
    label = "请你确认任务条件" if items else "准备执行任务"
    with operation(parsed.tool_name, label) as out:
        cfg.update(preferences=prefs, interrupts=items, interrupts_ready=True, question_count=len(items),
                   intake_call={"id": parsed.tool_call_id, "name": parsed.tool_name,
                                "state": "waiting" if items else "completed", "answered": []})
        if prefs.get("cadence"):
            cfg["cadence"] = prefs["cadence"]
        goal.clarifying_questions = [item["question"] for item in items]
        if items:
            cfg["resume_status"] = goal.status if goal.status in {"ACTIVE", "PAUSED"} else "DRAFT"
            goal.status = GoalStatus.WAITING_USER.value
        elif goal.status not in {"ACTIVE", "PAUSED"}:
            goal.status = GoalStatus.DRAFT.value
        goal.life_config = cfg
        out.update(questions=len(items), summary=f"待确认 {len(items)} 项" if items else "条件已齐备")


def pause_agent(goal, args, call_id):
    """Use the same continuation format for an action from the background agent."""
    cfg = goal.life_config or {}
    raw = args.get("items")
    if not isinstance(raw, list) or not raw:
        raise ModelError("request_user_input requires structured items")
    prefs, items = prepare_items(goal.kind, goal.description, dict(cfg.get("preferences") or {}), {"items": raw})
    if not items or len(items) != len(raw):
        raise ModelError("invalid agent question")
    dispatch(goal, GoalParsed(title=goal.title, description=goal.description, tool_name=ASK,
                              tool_call_id=call_id, preferences=prefs, items=items))
    return {"ok": True, "waiting_user": True, "questions": len(items)}
