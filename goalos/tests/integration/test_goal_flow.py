import pytest
from httpx import ASGITransport, AsyncClient

from goalos.db.base import init_db
from goalos.services.api.main import app


@pytest.fixture(autouse=True)
async def _db():
    await init_db()


@pytest.mark.asyncio
async def test_create_and_start_goal_hits_approval():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/goals",
            json={
                "description": "在 8 周内掌握 Agent Harness，每周 15 小时，需要 Sandbox、HITL、Memory，交付代码和架构文档。"
            },
        )
        assert resp.status_code == 200
        goal = resp.json()
        goal_id = goal["id"]

        if goal.get("status") == "WAITING_USER":
            ans = await client.post(
                f"/api/goals/{goal_id}/answer",
                json={"weekly_hours": 15, "deadline": "2027-02-15", "note": "ok"},
            )
            assert ans.status_code == 200

        start = await client.post(f"/api/goals/{goal_id}/start")
        assert start.status_code == 200
        body = start.json()
        assert body["goal_id"] == goal_id
        assert "steps" in body

        tasks = (await client.get(f"/api/goals/{goal_id}/tasks")).json()
        assert len(tasks) >= 1

        tools = (await client.get("/api/tools")).json()
        assert any(t["name"] == "sandbox.exec" for t in tools)
