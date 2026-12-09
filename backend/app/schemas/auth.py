from __future__ import annotations

from datetime import datetime

from pydantic import Field, StrictStr

from app.schemas.common import APIModel


class LoginRequest(APIModel):
    username: StrictStr = Field(min_length=1, max_length=64)
    password: StrictStr = Field(min_length=1, max_length=256)


class UserOut(APIModel):
    id: int
    username: str


class LoginResponse(APIModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    expires_at: datetime
    user: UserOut
