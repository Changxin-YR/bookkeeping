from __future__ import annotations

from typing import Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from app.schemas.common import APIModel, MAX_AMOUNT_CENTS


AccountType = Literal["CASH", "DEBIT_CARD", "CREDIT_CARD", "WECHAT", "ALIPAY", "OTHER"]


class AccountCreate(APIModel):
    name: StrictStr = Field(min_length=1, max_length=64)
    account_type: AccountType
    initial_balance_cents: StrictInt = Field(default=0, ge=-MAX_AMOUNT_CENTS, le=MAX_AMOUNT_CENTS)


class AccountUpdate(APIModel):
    name: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    account_type: AccountType | None = None
    is_archived: StrictBool | None = None


class AccountOut(APIModel):
    id: int
    name: str
    account_type: AccountType
    initial_balance_cents: int
    current_balance_cents: int
    is_archived: bool
    has_transactions: bool


class AccountListResponse(APIModel):
    total_balance_cents: int
    active_balance_cents: int
    items: list[AccountOut]
