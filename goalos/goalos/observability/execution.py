"""Public execution events. Only task metadata, timings and counts leave this module."""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from uuid import uuid4

from goalos.observability.trace import get_traces

log = logging.getLogger(__name__)
_current = ContextVar("execution", default=None)
_sink = ContextVar("execution_event_sink", default=None)
_parent = ContextVar("execution_observation", default=None)


class ModelError(RuntimeError):
    """Invalid tool call or unusable model output."""


def public_error(exc):
    name = type(exc).__name__
    if isinstance(exc, asyncio.CancelledError):
        return "cancelled", "本次执行已停止。"
    if isinstance(exc, TimeoutError) or "Timeout" in name:
        return "timeout", "等待响应超时，请稍后重试。"
    if name == "RateLimitError":
        return "rate_limit", "模型服务繁忙，请稍后重试。"
    if name in {"AuthenticationError", "PermissionDeniedError", "DeepSeekNotConfiguredError"}:
        return "configuration", "模型服务不可用，请检查服务配置。"
    if name in {"ValidationError", "JSONDecodeError"} or isinstance(exc, ModelError):
        return "bad_output", "模型没有返回完整可用的结果，请重试。"
    if type(exc) is ValueError:
        return "invalid", str(exc)[:150]
    return "execution_failed", "执行失败，请重试。若问题持续，可在观测页查找本次请求。"


def trace_id():
    return (_current.get() or {}).get("trace_id")


def elapsed(ctx):
    return round((time.perf_counter() - ctx["start"]) * 1000, 2)


def steps():
    return [dict(item) for item in (_current.get() or {}).get("steps", [])]


def _publish(ctx, item):
    sink = _sink.get()
    if sink:
        sink({"type": "progress", "trace_id": trace_id(), "step": dict(item)})
    ctx.setdefault("first_activity_ms", elapsed(ctx))


def stage(name):
    ctx = _current.get()
    if ctx:
        ctx["stages"].append({"name": name, "ms": elapsed(ctx)})


@contextmanager
def events_to(sink):
    token = _sink.set(sink)
    try:
        yield
    finally:
        _sink.reset(token)


def _end(obs, fields):
    if obs is not None:
        try:
            obs.update(**fields)
        except Exception:
            log.warning("Failed to update observation", exc_info=True)
        finally:
            try:
                obs.end()
            except Exception:
                log.warning("Failed to close observation", exc_info=True)


@contextmanager
def execution(name, *, kind, gid=None, tid=None):
    ctx = {"trace_id": tid or uuid4().hex, "start": time.perf_counter(), "stages": [],
           "steps": [], "status": "ok", "goal_id": gid, "kind": kind}
    token = _current.set(ctx)
    root = None
    stack = ExitStack()
    try:
        lf = get_traces()._langfuse
        if lf:
            from langfuse import propagate_attributes
            stack.enter_context(propagate_attributes(session_id=gid, trace_name=name, tags=[kind]))
            root = lf.start_observation(name=name, as_type="agent",
                trace_context={"trace_id": ctx["trace_id"]}, input={"kind": kind},
                metadata={"goal_id": gid, "kind": kind})
    except Exception:
        log.warning("Langfuse unavailable", exc_info=True)
    parent = _parent.set(root)
    try:
        stage("接收请求")
        yield ctx
    except BaseException as exc:
        ctx["code"], _ = public_error(exc)
        ctx["status"] = "failed" if ctx["code"] not in {"cancelled", "invalid"} else ctx["code"]
        raise
    finally:
        stage("结束")
        fields = dict(output={"status": ctx["status"], "steps": len(ctx["steps"])},
                      metadata={k: ctx[k] for k in ("goal_id", "kind", "status", "ttft", "first_activity_ms", "code") if k in ctx})
        if ctx.get("code"):
            fields.update(level="ERROR" if ctx["status"] == "failed" else "WARNING", status_message=ctx["code"])
        _end(root, fields)
        _parent.reset(parent)
        _current.reset(token)
        stack.close()


@contextmanager
def operation(name, label, *, kind="tool", model=None):
    """One real operation = one live timeline item and one timed child observation."""
    output = {}
    ctx = _current.get()
    if not ctx:
        yield output
        return
    item = dict(id=len(ctx["steps"]), name=name, label=label, kind=kind, state="running", ms=elapsed(ctx))
    ctx["steps"].append(item)
    stage(label)
    _publish(ctx, item)
    child = None
    parent = _parent.get()
    if parent:
        try:
            params = {"model": model} if model else {}
            child = parent.start_observation(name=name, as_type=kind, **params)
        except Exception:
            log.warning("Cannot open observation %s", name, exc_info=True)
    token = _parent.set(child or parent)
    fields = {}
    try:
        yield output
        if output.get("limited"):
            item["state"] = ctx["status"] = "limited"
            ctx["code"] = output["limited"]
            fields.update(level="WARNING", status_message=ctx["code"])
        else:
            item["state"] = "done"
    except BaseException as exc:
        code, _ = public_error(exc)
        item["state"] = "cancelled" if code == "cancelled" else "failed"
        fields.update(level="WARNING" if code in {"invalid", "cancelled"} else "ERROR", status_message=code)
        raise
    finally:
        _parent.reset(token)
        usage = output.pop("usage", None)
        if usage:
            fields["usage_details"] = usage
        fields["output"] = output or {"state": item["state"]}
        _end(child, fields)
        item["duration_ms"] = round(elapsed(ctx) - item["ms"], 1)
        if output.get("summary"):
            item["summary"] = output["summary"]
        _publish(ctx, item)


def record_usage(output, response):
    usage = getattr(response, "usage", None)
    if usage and isinstance(usage.prompt_tokens, int) and isinstance(usage.completion_tokens, int):
        output["usage"] = {"input": usage.prompt_tokens, "output": usage.completion_tokens,
                           "total": usage.prompt_tokens + usage.completion_tokens}
