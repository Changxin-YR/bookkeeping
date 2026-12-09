from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict


MAX_AMOUNT_CENTS = 1_000_000_000_000_000


class APIModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid", str_strip_whitespace=True)


class ErrorEnvelope(APIModel):
    code: str
    message: str
    detail: Any = None


class HealthResponse(APIModel):
    status: str
    timezone: str
