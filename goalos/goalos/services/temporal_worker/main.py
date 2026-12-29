from __future__ import annotations

import asyncio
import logging

from goalos.config import settings
from goalos.db.base import init_db
from goalos.services.temporal_worker.workflows import GoalExecutionWorkflow, run_goal_activity

log = logging.getLogger("goalos.temporal")


async def _run() -> None:
    await init_db()
    if not settings.temporal_enabled:
        log.error("GOALOS_TEMPORAL_ENABLED=false — temporal worker exiting")
        return

    from temporalio.client import Client
    from temporalio.worker import Worker

    client = await Client.connect(settings.temporal_host, namespace=settings.temporal_namespace)
    worker = Worker(
        client,
        task_queue=settings.temporal_task_queue,
        workflows=[GoalExecutionWorkflow],
        activities=[run_goal_activity],
    )
    log.info(
        "Temporal worker listening queue=%s host=%s",
        settings.temporal_task_queue,
        settings.temporal_host,
    )
    await worker.run()


def run() -> None:
    from goalos.util.asyncio_windows import run_async

    logging.basicConfig(level=logging.INFO)
    run_async(_run())


if __name__ == "__main__":
    run()
