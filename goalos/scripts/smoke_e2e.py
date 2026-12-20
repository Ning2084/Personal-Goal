"""End-to-end smoke: create goal → run → approve sandbox → verify complete."""

from __future__ import annotations

import asyncio
import json

from httpx import ASGITransport, AsyncClient

from goalos.db.base import init_db
from goalos.services.api.main import app


async def main() -> None:
    await init_db()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        desc = (
            "我希望在 8 周内掌握 Agent Harness，并完成一个可以用于面试展示的 Personal Agent 项目。"
            "我每周可以投入 15 小时。最终需要有代码、架构文档、演示和面试介绍。"
            "需要包含 Sandbox、HITL、Multi-Agent、Memory 和结果验证。"
        )
        goal = (await client.post("/api/goals", json={"description": desc})).json()
        print("created", goal["id"], goal["status"])
        if goal.get("status") == "WAITING_USER":
            goal = (
                await client.post(
                    f"/api/goals/{goal['id']}/answer",
                    json={"weekly_hours": 15, "deadline": "2027-02-15", "note": "demo"},
                )
            ).json()

        for i in range(8):
            result = (await client.post(f"/api/goals/{goal['id']}/start")).json()
            print(f"run[{i}]", result.get("status"), "steps", len(result.get("steps") or []))
            if result.get("status") == "COMPLETED":
                break
            approvals = (await client.get("/api/approvals?status=PENDING")).json()
            if approvals:
                apr = approvals[0]
                print("approve", apr["id"], apr["tool_name"])
                result = (
                    await client.post(
                        f"/api/approvals/{apr['id']}/decide",
                        json={"decision": "APPROVED"},
                    )
                ).json()
                print("after approval", result.get("status"))
                if result.get("status") == "COMPLETED":
                    break
            elif result.get("status") in {"COMPLETED", "BLOCKED", "FAILED", "CANCELLED"}:
                break

        final = (await client.get(f"/api/goals/{goal['id']}")).json()
        tasks = (await client.get(f"/api/goals/{goal['id']}/tasks")).json()
        arts = (await client.get(f"/api/goals/{goal['id']}/artifacts")).json()
        verify = (await client.post(f"/api/goals/{goal['id']}/verify")).json()
        print(
            json.dumps(
                {
                    "status": final["status"],
                    "progress": final["progress"],
                    "tasks": len(tasks),
                    "artifacts": [a["name"] for a in arts],
                    "verify": verify,
                },
                ensure_ascii=False,
                indent=2,
            )
        )


if __name__ == "__main__":
    asyncio.run(main())
