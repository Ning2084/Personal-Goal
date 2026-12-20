from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from goalos.config import settings
from goalos.db.base import get_session
from goalos.db.models import UserRow

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    return pwd_context.verify(password, password_hash)


def create_access_token(subject: str, extra: dict[str, Any] | None = None) -> str:
    payload: dict[str, Any] = {
        "sub": subject,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes),
        "iat": datetime.now(timezone.utc),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict[str, Any]:
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])


async def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_session),
) -> UserRow | None:
    if not settings.auth_required and creds is None:
        row = (await session.execute(select(UserRow).where(UserRow.id == "usr_demo"))).scalar_one_or_none()
        return row
    if creds is None:
        raise HTTPException(401, "missing bearer token")
    try:
        data = decode_token(creds.credentials)
    except JWTError as exc:
        raise HTTPException(401, "invalid token") from exc
    user_id = data.get("sub")
    if not user_id:
        raise HTTPException(401, "invalid subject")
    user = await session.get(UserRow, user_id)
    if not user:
        raise HTTPException(401, "user not found")
    return user
