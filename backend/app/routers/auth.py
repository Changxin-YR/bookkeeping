from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import jwt
from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import ExpiredSignatureError, InvalidTokenError
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.errors import AppError
from app.models import User
from app.schemas.auth import LoginRequest, LoginResponse, UserOut

router = APIRouter(prefix="/auth")
bearer_scheme = HTTPBearer(auto_error=False)
password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    return password_hash.verify(password, encoded)


def create_access_token(user_id: int, settings: Settings) -> tuple[str, datetime, int]:
    issued_at = datetime.now(timezone.utc)
    expires_at_utc = issued_at + timedelta(days=settings.jwt_expire_days)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "iat": issued_at,
        "exp": expires_at_utc,
        "iss": "bookkeeping",
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm="HS256")
    expires_at_local = expires_at_utc.astimezone(ZoneInfo(settings.tz))
    return token, expires_at_local, settings.jwt_expire_days * 24 * 60 * 60


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    if credentials is None:
        raise AppError(401, "INVALID_TOKEN")
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.jwt_secret,
            algorithms=["HS256"],
            issuer="bookkeeping",
            leeway=30,
            options={"require": ["sub", "iat", "exp", "iss"]},
        )
    except ExpiredSignatureError as exc:
        raise AppError(401, "TOKEN_EXPIRED") from exc
    except (InvalidTokenError, ValueError) as exc:
        raise AppError(401, "INVALID_TOKEN") from exc

    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject.isdigit():
        raise AppError(401, "INVALID_TOKEN")
    user = db.scalar(select(User).where(User.id == int(subject)))
    if user is None:
        raise AppError(401, "INVALID_TOKEN")
    return user


@router.post("/login", response_model=LoginResponse)
def login(data: LoginRequest, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> LoginResponse:
    user = db.scalar(select(User).where(User.username == data.username))
    if user is None or not verify_password(data.password, user.password_hash):
        raise AppError(401, "INVALID_CREDENTIALS")
    token, expires_at, expires_in = create_access_token(user.id, settings)
    return LoginResponse(
        access_token=token,
        expires_in=expires_in,
        expires_at=expires_at,
        user=UserOut.model_validate(user),
    )


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(current_user)
