from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta, timezone
from threading import Lock
from time import monotonic
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

import jwt
from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import ExpiredSignatureError, InvalidTokenError
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.errors import AppError
from app.models import AuthSession, User
from app.schemas.auth import LoginRequest, LoginResponse, UserOut

router = APIRouter(prefix="/auth")
bearer_scheme = HTTPBearer(auto_error=False)
password_hash = PasswordHash.recommended()

_LOGIN_WINDOW_SECONDS = 300.0
_LOGIN_MAX_ATTEMPTS = 30
_LOGIN_MAX_TRACKED_KEYS = 10_000
_login_attempts: dict[str, deque[float]] = {}
_login_lock = Lock()


def _prune_login_attempts(now: float) -> None:
    """Bound the failure map so unique usernames cannot exhaust memory."""
    stale = [
        key
        for key, timestamps in _login_attempts.items()
        if not timestamps or now - timestamps[-1] > _LOGIN_WINDOW_SECONDS
    ]
    for key in stale:
        _login_attempts.pop(key, None)
    while len(_login_attempts) >= _LOGIN_MAX_TRACKED_KEYS:
        _login_attempts.pop(next(iter(_login_attempts)), None)


def _login_attempt_key(request: Request, username: str) -> str:
    # nginx overwrites X-Real-IP with the socket peer, so it is safe to prefer
    # it over request.client (which is the proxy address behind nginx).
    forwarded = request.headers.get("x-real-ip", "").strip()
    host = forwarded or (request.client.host if request.client is not None else "unknown")
    return f"{host}:{username.strip().lower()}"


def _enforce_login_limit(key: str) -> None:
    now = monotonic()
    with _login_lock:
        attempts = _login_attempts.get(key)
        if attempts is None:
            return
        while attempts and now - attempts[0] > _LOGIN_WINDOW_SECONDS:
            attempts.popleft()
        if not attempts:
            _login_attempts.pop(key, None)
            return
        if len(attempts) >= _LOGIN_MAX_ATTEMPTS:
            raise AppError(429, "TOO_MANY_LOGIN_ATTEMPTS")


def _record_login_failure(key: str) -> None:
    now = monotonic()
    with _login_lock:
        if len(_login_attempts) >= _LOGIN_MAX_TRACKED_KEYS:
            _prune_login_attempts(now)
        attempts = _login_attempts.setdefault(key, deque())
        attempts.append(now)
        while attempts and now - attempts[0] > _LOGIN_WINDOW_SECONDS:
            attempts.popleft()


def _clear_login_failures(key: str) -> None:
    with _login_lock:
        _login_attempts.pop(key, None)


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    return password_hash.verify(password, encoded)


def create_access_token(
    user_id: int, settings: Settings, token_version: int = 0
) -> tuple[str, datetime, int, str, datetime]:
    issued_at = datetime.now(timezone.utc)
    expires_at_utc = issued_at + timedelta(days=settings.jwt_expire_days)
    jti = uuid4().hex
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "iat": issued_at,
        "exp": expires_at_utc,
        "iss": "bookkeeping",
        "ver": token_version,
        "jti": jti,
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm="HS256")
    expires_at_local = expires_at_utc.astimezone(ZoneInfo(settings.tz))
    return token, expires_at_local, settings.jwt_expire_days * 24 * 60 * 60, jti, expires_at_utc


def get_current_auth(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> tuple[User, AuthSession]:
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
    jti = payload.get("jti")
    if not isinstance(subject, str) or not subject.isdigit() or not isinstance(jti, str):
        raise AppError(401, "INVALID_TOKEN")
    user = db.scalar(select(User).where(User.id == int(subject)))
    if user is None:
        raise AppError(401, "INVALID_TOKEN")
    token_version = payload.get("ver", 0)
    if not isinstance(token_version, int) or token_version != user.token_version:
        raise AppError(401, "INVALID_TOKEN")
    session = db.scalar(
        select(AuthSession).where(
            AuthSession.jti == jti,
            AuthSession.user_id == user.id,
        )
    )
    if session is None or session.revoked_at is not None:
        raise AppError(401, "INVALID_TOKEN")
    if session.expires_at <= datetime.now(timezone.utc):
        raise AppError(401, "TOKEN_EXPIRED")
    return user, session


def get_current_user(auth: tuple[User, AuthSession] = Depends(get_current_auth)) -> User:
    return auth[0]


@router.post("/login", response_model=LoginResponse)
def login(
    data: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LoginResponse:
    attempt_key = _login_attempt_key(request, data.username)
    _enforce_login_limit(attempt_key)
    user = db.scalar(select(User).where(User.username == data.username))
    if user is None or not verify_password(data.password, user.password_hash):
        _record_login_failure(attempt_key)
        raise AppError(401, "INVALID_CREDENTIALS")
    _clear_login_failures(attempt_key)
    token, expires_at, expires_in, jti, expires_at_utc = create_access_token(
        user.id, settings, user.token_version
    )
    db.add(AuthSession(jti=jti, user_id=user.id, expires_at=expires_at_utc))
    db.commit()
    return LoginResponse(
        access_token=token,
        expires_in=expires_in,
        expires_at=expires_at,
        user=UserOut.model_validate(user),
    )


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(current_user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    auth: tuple[User, AuthSession] = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> Response:
    _, session = auth
    session.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
