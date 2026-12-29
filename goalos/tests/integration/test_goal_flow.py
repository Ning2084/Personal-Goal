import pytest
from httpx import ASGITransport, AsyncClient

from goalos.db.base import init_db
from goalos.services.api.main import app


@pytest.fixture(autouse=True)
async def _db():
    await init_db()


@pytest.mark.asyncio
async def test_create_goal_requires_login(monkeypatch):
    from goalos.config import settings

    monkeypatch.setattr(settings, "deepseek_api_key", None)
    monkeypatch.setattr(settings, "openai_api_key", None)
    monkeypatch.setattr(settings, "allow_heuristic", False)

    transport = ASGITransport(app=app)
    payload = {"kind": "news_brief", "description": "每天早上整理科技新闻"}
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        anon = await client.post("/api/goals", json=payload)
        assert anon.status_code == 401

        reg = await client.post(
            "/api/auth/register",
            json={"email": "flow@goalos.local", "password": "test-pass-1", "name": "Flow"},
        )
        assert reg.status_code == 200
        token = reg.json()["access_token"]

        authed = await client.post(
            "/api/goals",
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
        )
        assert authed.status_code == 503
