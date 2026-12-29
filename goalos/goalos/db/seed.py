"""关闭鉴权时的演示用户。生产默认 auth_required=true，不会插入这一行。"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from goalos.config import settings
from goalos.db.base import SessionLocal
from goalos.db.models import UserRow

log = logging.getLogger("goalos.seed")

DEMO_USER_ID = "usr_demo"
DEMO_EMAIL = "demo@goalos.local"
DEMO_NAME = "Demo User"


async def ensure_demo_user() -> None:
    """幂等创建 usr_demo。已存在、邮箱被占用、或鉴权仍开启时什么都不做。"""
    if settings.auth_required:
        return
    password = (settings.demo_password or "").strip()
    if len(password) < 8:
        log.warning("demo user skipped: GOALOS_DEMO_PASSWORD must be at least 8 characters")
        return
    from goalos.auth.jwt_auth import hash_password

    async with SessionLocal() as session:
        if await session.get(UserRow, DEMO_USER_ID) is not None:
            return
        taken = (
            await session.execute(select(UserRow).where(UserRow.email == DEMO_EMAIL))
        ).scalar_one_or_none()
        if taken is not None:
            return
        session.add(
            UserRow(
                id=DEMO_USER_ID,
                email=DEMO_EMAIL,
                name=DEMO_NAME,
                password_hash=hash_password(password),
            )
        )
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
