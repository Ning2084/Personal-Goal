from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from goalos.config import settings

log = logging.getLogger("goalos.observability")


class TraceCollector:
    """
    Observability: Langfuse is the primary sink (Harness §20 / §23).
    Local session buffer mirrors Session → Trace → Span for the Web console.
    Uses Langfuse Python SDK v3+ observation API.
    """

    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, Any]] = {}
        self._langfuse = None
        self._active: dict[str, Any] = {}
        self._init_langfuse()

    def _init_langfuse(self) -> None:
        if not settings.langfuse_enabled:
            return
        if not settings.langfuse_public_key or not settings.langfuse_secret_key:
            log.info("Langfuse enabled but keys missing — local buffer only until keys are set")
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
            log.warning("Langfuse init failed: %s", exc)
            self._langfuse = None

    def ensure_session(self, goal_id: str) -> dict[str, Any]:
        if goal_id not in self.sessions:
            self.sessions[goal_id] = {"goal_id": goal_id, "traces": []}
        return self.sessions[goal_id]

    def start_trace(self, goal_id: str, run_id: str, agent_name: str) -> str:
        session = self.ensure_session(goal_id)
        trace_id = f"tr_{uuid4().hex[:10]}"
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
        if self._langfuse:
            try:
                obs = self._langfuse.start_observation(
                    name=f"goal:{goal_id}",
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

        parent = self._active.get(trace_id)
        if self._langfuse and parent is not None:
            try:
                child = parent.start_observation(
                    name=f"{kind}:{name}",
                    as_type="span",
                    metadata={"payload": payload or {}, "tokens": tokens, "cost": cost},
                )
                if hasattr(child, "end"):
                    child.end()
                elif hasattr(child, "update"):
                    child.update(output=payload or {})
            except Exception as exc:  # noqa: BLE001
                log.debug("langfuse child observation failed: %s", exc)

    def flush(self) -> None:
        for trace_id, obs in list(self._active.items()):
            try:
                if hasattr(obs, "end"):
                    obs.end()
            except Exception:  # noqa: BLE001
                pass
            self._active.pop(trace_id, None)
        if self._langfuse:
            try:
                self._langfuse.flush()
            except Exception:  # noqa: BLE001
                pass

    def get_session(self, goal_id: str) -> dict[str, Any]:
        return self.ensure_session(goal_id)


traces = TraceCollector()
