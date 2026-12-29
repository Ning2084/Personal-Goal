from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from goalos.config import settings

log = logging.getLogger("goalos.temporal.client")


class TemporalUnavailable(RuntimeError):
    """验收：Temporal 不可用时禁止同步降级执行。"""


async def _connect():
    from temporalio.client import Client

    return await Client.connect(settings.temporal_host, namespace=settings.temporal_namespace)


async def start_goal_workflow(goal_id: str) -> dict[str, Any]:
    if not settings.temporal_enabled:
        raise TemporalUnavailable("GOALOS_TEMPORAL_ENABLED=false；验收要求 Temporal")
    try:
        from goalos.services.temporal_worker.workflows import GoalExecutionWorkflow

        client = await _connect()
        handle = await client.start_workflow(
            GoalExecutionWorkflow.run,
            goal_id,
            id=f"goal-{goal_id}-{uuid4().hex[:8]}",
            task_queue=settings.temporal_task_queue,
        )
        return {"started": True, "workflow_id": handle.id, "run_id": handle.result_run_id}
    except TemporalUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001
        log.error("Temporal start failed: %s", exc)
        raise TemporalUnavailable(f"Temporal 启动失败: {exc}") from exc


async def terminate_goal_workflow(workflow_id: str | None, *, reason: str = "user pause") -> dict[str, Any]:
    """停止进行中的 Goal Workflow；无 id 或已结束则视为成功跳过。"""
    if not workflow_id or not settings.temporal_enabled:
        return {"terminated": False, "skipped": True}
    try:
        client = await _connect()
        handle = client.get_workflow_handle(workflow_id)
        await handle.terminate(reason)
        return {"terminated": True, "workflow_id": workflow_id}
    except Exception as exc:  # noqa: BLE001
        log.warning("Temporal terminate %s failed (may already finished): %s", workflow_id, exc)
        return {"terminated": False, "workflow_id": workflow_id, "error": str(exc)}
