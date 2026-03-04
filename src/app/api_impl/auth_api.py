from __future__ import annotations

import os
import uuid
from datetime import timedelta
from typing import Any, Dict, Optional

from sqlalchemy import select, func

from app.db import db_session
from app.errors import AppError
from app.security import (
    hash_password,
    verify_password,
    make_access_token,
    make_refresh_token,
    decode_refresh_token,
)
from app import models_db as m
from app.api_impl.common import dt_now, normalize_payload


def authRegister(body: Any) -> Dict[str, Any]:
    payload = normalize_payload(body)
    email = payload.get("email")
    password = payload.get("password")
    role = payload.get("role")

    if not email or not password or not role:
        raise AppError("VALIDATION_ERROR", "Missing required fields", 400, {"fields": ["email", "password", "role"]})

    if role not in ("USER", "SELLER", "ADMIN"):
        raise AppError("VALIDATION_ERROR", "Invalid role", 400, {"field": "role"})

    with db_session() as session:
        exists = session.execute(select(func.count()).select_from(m.UserEntity).where(m.UserEntity.email == email)).scalar_one()
        if exists and int(exists) > 0:
            raise AppError("VALIDATION_ERROR", "Email already registered", 400, {"field": "email"})

        user = m.UserEntity(
            id=uuid.uuid4(),
            email=email,
            password_hash=hash_password(password),
            role=m.Role(role),
        )
        session.add(user)
        session.flush()

        access = make_access_token(str(user.id), role)
        refresh = make_refresh_token(str(user.id))

        rt = m.RefreshTokenEntity(
            id=uuid.uuid4(),
            user_id=user.id,
            token=refresh,
            expires_at=dt_now() + timedelta(days=int(os.getenv("REFRESH_TTL_DAYS", "14"))),
            revoked=False,
        )
        session.add(rt)

        return {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "Bearer",
            "expires_in_seconds": int(os.getenv("ACCESS_TTL_MINUTES", "20")) * 60,
        }


def authLogin(body: Any) -> Dict[str, Any]:
    payload = normalize_payload(body)
    email = payload.get("email")
    password = payload.get("password")
    if not email or not password:
        raise AppError("VALIDATION_ERROR", "Missing required fields", 400, {"fields": ["email", "password"]})

    with db_session() as session:
        user: Optional[m.UserEntity] = session.execute(select(m.UserEntity).where(m.UserEntity.email == email)).scalar_one_or_none()
        if user is None or not verify_password(password, user.password_hash):
            raise AppError("TOKEN_INVALID", "Invalid credentials", 401)

        access = make_access_token(str(user.id), user.role.value)
        refresh = make_refresh_token(str(user.id))

        rt = m.RefreshTokenEntity(
            id=uuid.uuid4(),
            user_id=user.id,
            token=refresh,
            expires_at=dt_now() + timedelta(days=int(os.getenv("REFRESH_TTL_DAYS", "14"))),
            revoked=False,
        )
        session.add(rt)

        return {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "Bearer",
            "expires_in_seconds": int(os.getenv("ACCESS_TTL_MINUTES", "20")) * 60,
        }


def authRefresh(body: Any) -> Dict[str, Any]:
    payload = normalize_payload(body)
    refresh_token = payload.get("refresh_token")
    if not refresh_token:
        raise AppError("VALIDATION_ERROR", "Missing refresh_token", 400, {"field": "refresh_token"})

    payload = decode_refresh_token(refresh_token)
    user_id = payload.get("sub")
    if not user_id:
        raise AppError("REFRESH_TOKEN_INVALID", "Invalid refresh token", 401)

    with db_session() as session:
        token_row: Optional[m.RefreshTokenEntity] = session.execute(
            select(m.RefreshTokenEntity).where(m.RefreshTokenEntity.token == refresh_token)
        ).scalar_one_or_none()
        if token_row is None or token_row.revoked:
            raise AppError("REFRESH_TOKEN_INVALID", "Invalid refresh token", 401)

        user: Optional[m.UserEntity] = session.execute(select(m.UserEntity).where(m.UserEntity.id == uuid.UUID(user_id))).scalar_one_or_none()
        if user is None:
            raise AppError("REFRESH_TOKEN_INVALID", "Invalid refresh token", 401)

        access = make_access_token(str(user.id), user.role.value)
        return {
            "access_token": access,
            "refresh_token": refresh_token,
            "token_type": "Bearer",
            "expires_in_seconds": int(os.getenv("ACCESS_TTL_MINUTES", "20")) * 60,
        }
