from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from goalos.config import settings

log = logging.getLogger("goalos.temporal.client")


async def start_goal_workflow(goal_id: str) -> dict[str, Any]:
    if not settings.temporal_enabled:
        return {"started": False, "reason": "temporal_disabled"}
    try:
        from temporalio.client import Client

        from goalos.services.temporal_worker.workflows import GoalExecutionWorkflow

        client = await Client.connect(settings.temporal_host, namespace=settings.temporal_namespace)
        handle = await client.start_workflow(
            GoalExecutionWorkflow.run,
            goal_id,
            id=f"goal-{goal_id}-{uuid4().hex[:8]}",
            task_queue=settings.temporal_task_queue,
        )
        return {"started": True, "workflow_id": handle.id, "run_id": handle.result_run_id}
    except Exception as exc:  # noqa: BLE001
        log.warning("Temporal start failed: %s", exc)
        return {"started": False, "reason": str(exc)}
