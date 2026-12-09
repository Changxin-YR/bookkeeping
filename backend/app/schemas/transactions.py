from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, StrictInt, StrictStr

from app.schemas.common import APIModel, MAX_AMOUNT_CENTS


TransactionType = Literal["EXPENSE", "INCOME", "REFUND", "TRANSFER"]


class TransactionCreate(APIModel):
    tx_type: TransactionType
    amount_cents: StrictInt = Field(gt=0, le=MAX_AMOUNT_CENTS)
    account_id: StrictInt = Field(gt=0)
    to_account_id: StrictInt | None = Field(default=None, gt=0)
    category_id: StrictInt | None = Field(default=None, gt=0)
    occurred_at: datetime
    merchant: StrictStr = Field(default="", max_length=128)
    note: StrictStr = Field(default="", max_length=255)
    refund_of_transaction_id: StrictInt | None = Field(default=None, gt=0)


class TransactionUpdate(APIModel):
    tx_type: TransactionType | None = None
    amount_cents: StrictInt | None = Field(default=None, gt=0, le=MAX_AMOUNT_CENTS)
    account_id: StrictInt | None = Field(default=None, gt=0)
    to_account_id: StrictInt | None = Field(default=None, gt=0)
    category_id: StrictInt | None = Field(default=None, gt=0)
    occurred_at: datetime | None = None
    merchant: StrictStr | None = Field(default=None, max_length=128)
    note: StrictStr | None = Field(default=None, max_length=255)
    refund_of_transaction_id: StrictInt | None = Field(default=None, gt=0)


class TransactionOut(APIModel):
    id: int
    tx_type: TransactionType
    amount_cents: int
    account_id: int
    account_name: str
    account_is_archived: bool
    to_account_id: int | None
    to_account_name: str | None
    category_id: int | None
    category_name: str | None
    category_is_archived: bool | None
    category_l1_id: int | None
    category_l1_name: str | None
    occurred_at: datetime
    merchant: str
    note: str
    source: str
    import_batch_id: int | None
    refund_of_transaction_id: int | None


class TransactionListResponse(APIModel):
    total: int
    scope_net_expense_cents: int
    scope_income_cents: int
    items: list[TransactionOut]


class BatchCategoryRequest(APIModel):
    transaction_ids: list[StrictInt] = Field(min_length=1)
    category_id: StrictInt = Field(gt=0)


class BatchCategoryResponse(APIModel):
    updated_count: int
