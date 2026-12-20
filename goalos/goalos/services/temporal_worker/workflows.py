from __future__ import annotations

from datetime import timedelta
from typing import Any

from temporalio import activity, workflow
from temporalio.common import RetryPolicy


@activity.defn(name="run_goal_activity")
async def run_goal_activity(goal_id: str) -> dict[str, Any]:
    from goalos.agent_kernel.loop import AgentRuntime
    from goalos.db.base import SessionLocal

    async with SessionLocal() as session:
        runtime = AgentRuntime(session)
        return await runtime.run_goal(goal_id)


@workflow.defn(name="GoalExecutionWorkflow")
class GoalExecutionWorkflow:
    """Durable Goal execution workflow (Harness §23 Temporal)."""

    @workflow.run
    async def run(self, goal_id: str) -> dict[str, Any]:
        return await workflow.execute_activity(
            run_goal_activity,
            goal_id,
            start_to_close_timeout=timedelta(minutes=30),
            retry_policy=RetryPolicy(maximum_attempts=3),
        )
