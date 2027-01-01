from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from goalos.config import settings

log = logging.getLogger("goalos.observability")


class TraceCollector:
    """验收：Langfuse 为主观测；并打 OpenTelemetry span。本地 buffer 仅作 UI 镜像。"""

    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, Any]] = {}
        self._langfuse = None
        self._active: dict[str, Any] = {}
        self._tracer = None
        self._otel_spans: dict[str, Any] = {}
        if settings.otel_enabled:
            try:
                from goalos.observability.otel_setup import get_tracer

                self._tracer = get_tracer("goalos.agent")
            except Exception as exc:  # noqa: BLE001
                log.warning("OTel tracer unavailable: %s", exc)
        self._init_langfuse()

    def _init_langfuse(self) -> None:
        if not settings.langfuse_enabled:
            return
        if not settings.langfuse_public_key or not settings.langfuse_secret_key:
            msg = "Langfuse Key 未配置"
            if settings.require_stack:
                raise RuntimeError(f"{msg}；验收禁止仅本地 buffer")
            log.warning("%s — relaxed 模式仅本地 buffer", msg)
            return
        try:
            from langfuse import Langfuse

            self._langfuse = Langfuse(
                public_key=settings.langfuse_public_key,
                secret_key=settings.langfuse_secret_key,
                host=settings.langfuse_host,
            )
            log.info("Langfuse client connected host=%s", settings.langfuse_host)
        except Exception as exc:  # noqa: BLE001
            if settings.require_stack:
                raise RuntimeError(f"Langfuse 初始化失败: {exc}") from exc
            log.warning("Langfuse init failed: %s", exc)
            self._langfuse = None

    def _redis_key(self, goal_id: str) -> str:
        return f"goalos:trace:{goal_id}"

    def _persist_session(self, goal_id: str) -> None:
        """跨进程：Worker 写追踪，API 读 Redis 镜像。"""
        if not settings.redis_enabled:
            return
        session = self.sessions.get(goal_id)
        if not session:
            return
        try:
            from goalos.queue import redis_queue
            import json

            client = redis_queue.connect()
            if client:
                client.set(self._redis_key(goal_id), json.dumps(session, ensure_ascii=False, default=str), ex=86400 * 7)
        except Exception as exc:  # noqa: BLE001
            log.debug("trace redis persist failed: %s", exc)

    def _load_redis_session(self, goal_id: str) -> dict[str, Any] | None:
        if not settings.redis_enabled:
            return None
        try:
            from goalos.queue import redis_queue
            import json

            client = redis_queue.connect()
            if not client:
                return None
            raw = client.get(self._redis_key(goal_id))
            if not raw:
                return None
            data = json.loads(raw)
            if isinstance(data, dict) and "traces" in data:
                return data
        except Exception as exc:  # noqa: BLE001
            log.debug("trace redis load failed: %s", exc)
        return None

    def ensure_session(self, goal_id: str) -> dict[str, Any]:
        if goal_id not in self.sessions:
            cached = self._load_redis_session(goal_id)
            self.sessions[goal_id] = cached or {"goal_id": goal_id, "traces": []}
        return self.sessions[goal_id]

    def start_trace(self, goal_id: str, run_id: str, agent_name: str) -> str:
        session = self.ensure_session(goal_id)
        trace_id = uuid4().hex
        session["traces"].append(
            {
                "trace_id": trace_id,
                "run_id": run_id,
                "agent_name": agent_name,
                "spans": [],
                "started_at": datetime.now(timezone.utc).isoformat(),
                "tokens": 0,
                "cost": 0.0,
            }
        )
        self._persist_session(goal_id)
        if self._tracer:
            span = self._tracer.start_span(f"goal:{goal_id}")
            span.set_attribute("goal_id", goal_id)
            span.set_attribute("run_id", run_id)
            span.set_attribute("agent_name", agent_name)
            self._otel_spans[trace_id] = span
        if self._langfuse:
            try:
                obs = self._langfuse.start_observation(
                    name=f"goal:{goal_id}",
                    trace_context={"trace_id": trace_id},
                    as_type="span",
                    metadata={
                        "run_id": run_id,
                        "agent_type": agent_name,
                        "goal_id": goal_id,
                        "session_id": goal_id,
                        "local_trace_id": trace_id,
                    },
                )
                self._active[trace_id] = obs
            except Exception as exc:  # noqa: BLE001
                log.debug("langfuse.start_observation failed: %s", exc)
        return trace_id

    def add_span(
        self,
        goal_id: str,
        trace_id: str,
        kind: str,
        name: str,
        payload: dict[str, Any] | None = None,
        *,
        tokens: int = 0,
        cost: float = 0.0,
    ) -> None:
        session = self.sessions.get(goal_id)
        if not session:
            return
        span_id = f"sp_{uuid4().hex[:8]}"
        for tr in session["traces"]:
            if tr["trace_id"] == trace_id:
                tr["spans"].append(
                    {
                        "span_id": span_id,
                        "kind": kind,
                        "name": name,
                        "payload": payload or {},
                        "at": datetime.now(timezone.utc).isoformat(),
                        "tokens": tokens,
                        "cost": cost,
                    }
                )
                tr["tokens"] = int(tr.get("tokens") or 0) + tokens
                tr["cost"] = float(tr.get("cost") or 0.0) + cost
                break
        self._persist_session(goal_id)

        parent_otel = self._otel_spans.get(trace_id)
        if self._tracer and parent_otel is not None:
            with self._tracer.start_as_current_span(f"{kind}:{name}", context=None) as child:
                child.set_attribute("kind", kind)
                child.set_attribute("tokens", tokens)

        parent = self._active.get(trace_id)
        if self._langfuse and parent is not None:
            try:
                child = parent.start_observation(
                    name=f"{kind}:{name}",
                    as_type="tool" if kind == "tool" else "span",
                    level="ERROR" if isinstance(payload, dict) and payload.get("ok") is False and not payload.get("needs_approval") else "DEFAULT",
                    metadata={"tokens": tokens, "cost": cost},
                )
                if hasattr(child, "end"):
                    child.end()
            except Exception as exc:  # noqa: BLE001
                log.debug("langfuse child observation failed: %s", exc)

    def finish(self, trace_id, status, code=None):
        obs = self._active.pop(trace_id, None)
        if obs:
            try:
                obs.update(output={"status": status}, level="ERROR" if status == "FAILED" else "DEFAULT",
                           status_message=code)
                obs.end()
            except Exception:
                log.warning("Trace close failed", exc_info=True)
        span = self._otel_spans.pop(trace_id, None)
        if span:
            span.end()

    def flush(self) -> None:
        for trace_id, obs in list(self._active.items()):
            try:
                if hasattr(obs, "end"):
                    obs.end()
            except Exception:  # noqa: BLE001
                pass
            self._active.pop(trace_id, None)
        for span in list(self._otel_spans.values()):
            try:
                span.end()
            except Exception:  # noqa: BLE001
                pass
        self._otel_spans.clear()
        if self._langfuse:
            try:
                self._langfuse.flush()
            except Exception:  # noqa: BLE001
                pass

    def get_session(self, goal_id: str) -> dict[str, Any]:
        # API 进程优先读 Redis（Worker 写入的镜像）
        cached = self._load_redis_session(goal_id)
        local = self.sessions.get(goal_id)
        if cached and local:
            # 合并：取 traces 更长的一侧
            if len(cached.get("traces") or []) >= len(local.get("traces") or []):
                self.sessions[goal_id] = cached
                return cached
            return local
        if cached:
            self.sessions[goal_id] = cached
            return cached
        return self.ensure_session(goal_id)


# 延迟初始化：测试可先设 require_stack=false
traces: TraceCollector | None = None


def get_traces() -> TraceCollector:
    global traces
    if traces is None:
        traces = TraceCollector()
    return traces
