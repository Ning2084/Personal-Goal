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
    """可选鉴权：未登录且关闭 auth_required 时回退演示用户。"""
    if creds is None:
        if not settings.auth_required:
            row = (await session.execute(select(UserRow).where(UserRow.id == "usr_demo"))).scalar_one_or_none()
            return row
        raise HTTPException(401, detail={"code": "UNAUTHORIZED", "message": "未登录或令牌缺失"})
    try:
        data = decode_token(creds.credentials)
    except JWTError as exc:
        raise HTTPException(401, detail={"code": "INVALID_TOKEN", "message": "登录已失效，请重新登录"}) from exc
    user_id = data.get("sub")
    if not user_id:
        raise HTTPException(401, detail={"code": "INVALID_TOKEN", "message": "无效的登录凭证"})
    user = await session.get(UserRow, user_id)
    if not user:
        raise HTTPException(401, detail={"code": "USER_NOT_FOUND", "message": "用户不存在"})
    return user


async def require_user(user: UserRow | None = Depends(get_current_user)) -> UserRow:
    """强制登录用户（验收默认 auth_required=true）。"""
    if user is None:
        raise HTTPException(401, detail={"code": "UNAUTHORIZED", "message": "请先登录"})
    return user
