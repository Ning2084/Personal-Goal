import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from goalos.config import settings
from goalos.db.base import SessionLocal, init_db
from goalos.db.models import UserRow
from goalos.db.seed import DEMO_EMAIL, DEMO_USER_ID, ensure_demo_user
from goalos.services.api.main import app


@pytest.fixture(autouse=True)
async def _db():
    await init_db()


@pytest.mark.asyncio
async def test_auth_disabled_falls_back_to_seeded_demo_user(monkeypatch):
    """关闭鉴权时 init_db 会创建 usr_demo，未带 token 也能通过 require_user。"""
    monkeypatch.setattr(settings, "deepseek_api_key", None)
    monkeypatch.setattr(settings, "openai_api_key", None)
    monkeypatch.setattr(settings, "allow_heuristic", False)
    assert settings.auth_required is False

    transport = ASGITransport(app=app)
    payload = {"kind": "news_brief", "description": "每天早上整理科技新闻"}
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        me = await client.get("/api/auth/me")
        assert me.status_code == 200
        body = me.json()
        assert body["id"] == DEMO_USER_ID
        assert body["email"] == DEMO_EMAIL

        login = await client.post(
            "/api/auth/login",
            json={"email": DEMO_EMAIL, "password": settings.demo_password},
        )
        assert login.status_code == 200
        assert login.json()["user"]["id"] == DEMO_USER_ID

        # 已通过演示用户鉴权；没有 DeepSeek Key 时创建目标是 503，不是 401。
        created = await client.post("/api/goals", json=payload)
        assert created.status_code == 503


@pytest.mark.asyncio
async def test_auth_required_rejects_anonymous_and_accepts_token(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "deepseek_api_key", None)
    monkeypatch.setattr(settings, "openai_api_key", None)
    monkeypatch.setattr(settings, "allow_heuristic", False)

    transport = ASGITransport(app=app)
    payload = {"kind": "news_brief", "description": "每天早上整理科技新闻"}
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        anon_me = await client.get("/api/auth/me")
        anon_goal = await client.post("/api/goals", json=payload)
        assert anon_me.status_code == 401
        assert anon_goal.status_code == 401

        reg = await client.post(
            "/api/auth/register",
            json={"email": "flow@goalos.local", "password": "test-pass-1", "name": "Flow"},
        )
        assert reg.status_code == 200
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        authed_me = await client.get("/api/auth/me", headers=headers)
        assert authed_me.status_code == 200
        assert authed_me.json()["email"] == "flow@goalos.local"

        # 令牌有效。创建目标仍因未配置 DeepSeek 返回 503，而不是 401。
        authed_goal = await client.post("/api/goals", json=payload, headers=headers)
        assert authed_goal.status_code == 503


@pytest.mark.asyncio
async def test_demo_user_is_not_seeded_when_auth_required(monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    async with SessionLocal() as session:
        row = (
            await session.execute(select(UserRow).where(UserRow.id == DEMO_USER_ID))
        ).scalar_one_or_none()
        if row is not None:
            await session.delete(row)
            await session.commit()

    await ensure_demo_user()
    async with SessionLocal() as session:
        missing = await session.get(UserRow, DEMO_USER_ID)
        assert missing is None

    monkeypatch.setattr(settings, "auth_required", False)
    await ensure_demo_user()
    async with SessionLocal() as session:
        restored = await session.get(UserRow, DEMO_USER_ID)
        assert restored is not None
        assert restored.email == DEMO_EMAIL
