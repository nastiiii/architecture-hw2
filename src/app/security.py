from __future__ import annotations

import os
import time
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Optional, Dict, Any

import jwt
from fastapi import Header
from passlib.context import CryptContext

from app.errors import AppError

JWT_SECRET = os.getenv("JWT_SECRET", "CHANGE_ME_very_long_secret_please_32+chars")
ACCESS_TTL_MINUTES = int(os.getenv("ACCESS_TTL_MINUTES", "20"))
REFRESH_TTL_DAYS = int(os.getenv("REFRESH_TTL_DAYS", "14"))

pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
_current_user_id: ContextVar[Optional[str]] = ContextVar("current_user_id", default=None)
_current_authorization: ContextVar[Optional[str]] = ContextVar("current_authorization", default=None)


@dataclass(frozen=True)
class Principal:
    user_id: str
    role: str


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


def _now() -> int:
    return int(time.time())


def make_access_token(user_id: str, role: str) -> str:
    exp = _now() + ACCESS_TTL_MINUTES * 60
    payload = {"sub": user_id, "role": role, "type": "access", "exp": exp}
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def make_refresh_token(user_id: str) -> str:
    exp = _now() + REFRESH_TTL_DAYS * 24 * 60 * 60
    payload = {"sub": user_id, "type": "refresh", "exp": exp}
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def decode_token(token: str) -> Dict[str, Any]:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise AppError("TOKEN_EXPIRED", "Access token expired", 401)
    except jwt.InvalidTokenError:
        raise AppError("TOKEN_INVALID", "Invalid token", 401)


def decode_refresh_token(token: str) -> Dict[str, Any]:
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise AppError("REFRESH_TOKEN_INVALID", "Refresh token expired", 401)
    except jwt.InvalidTokenError:
        raise AppError("REFRESH_TOKEN_INVALID", "Invalid refresh token", 401)

    if payload.get("type") != "refresh":
        raise AppError("REFRESH_TOKEN_INVALID", "Invalid refresh token", 401)
    return payload


def get_principal(authorization: Optional[str] = Header(default=None)) -> Principal:
    if not isinstance(authorization, str):
        authorization = _current_authorization.get()
    if not authorization:
        raise AppError("TOKEN_INVALID", "Missing Authorization header", 401)

    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise AppError("TOKEN_INVALID", "Invalid Authorization header", 401)

    payload = decode_token(parts[1])
    if payload.get("type") != "access":
        raise AppError("TOKEN_INVALID", "Invalid access token", 401)

    user_id = payload.get("sub")
    role = payload.get("role")
    if not user_id or not role:
        raise AppError("TOKEN_INVALID", "Invalid access token", 401)

    uid = str(user_id)
    _current_user_id.set(uid)
    return Principal(user_id=uid, role=str(role))


def require_role(principal: Principal, allowed: set[str]) -> None:
    if principal.role not in allowed:
        raise AppError("ACCESS_DENIED", "Access denied", 403)


def reset_current_user_id() -> None:
    _current_user_id.set(None)
    _current_authorization.set(None)


def get_current_user_id() -> Optional[str]:
    return _current_user_id.get()


def set_current_authorization(value: Optional[str]) -> None:
    _current_authorization.set(value)
