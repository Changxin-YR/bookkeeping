from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from app.schemas.common import APIModel


ImportSource = Literal["WECHAT", "ALIPAY"]
ImportStatus = Literal["PREVIEW", "COMMITTED", "ROLLED_BACK"]
TransactionType = Literal["EXPENSE", "INCOME", "REFUND", "TRANSFER"]


class ImportSummary(APIModel):
    total_rows: StrictInt
    invalid_rows: StrictInt
    duplicate_rows_hint: StrictInt
    valid_rows: StrictInt
    expense_cents: StrictInt
    income_cents: StrictInt
    refund_cents: StrictInt
    transfer_count: StrictInt
    unconfirmed_count: StrictInt
    collision_count: StrictInt


class ImportRowOut(APIModel):
    staging_id: StrictInt
    row_index: StrictInt
    tx_type: TransactionType
    amount_cents: StrictInt
    occurred_at: datetime
    merchant: str
    item_desc: str
    raw_tx_kind: str
    raw_pay_method: str
    suggested_account_id: StrictInt | None = None
    suggested_to_account_id: StrictInt | None = None
    suggested_category_id: StrictInt | None = None
    match_source: str
    is_duplicate: StrictBool
    is_hash_id: StrictBool
    id_collision: StrictBool
    parent_external_tx_id: str | None = None


class ImportPreviewResponse(APIModel):
    batch_id: StrictInt
    source: ImportSource
    filename: str
    expires_at: datetime
    summary: ImportSummary
    unmapped_pay_methods: list[str]
    rows: list[ImportRowOut]


class PaymentAccountMappingInput(APIModel):
    raw_pay_method: StrictStr = Field(min_length=1, max_length=128)
    account_id: StrictInt = Field(gt=0)
    remember: StrictBool = False


class ImportCommitRow(APIModel):
    staging_id: StrictInt = Field(gt=0)
    include: StrictBool = True
    account_id: StrictInt | None = Field(default=None, gt=0)
    to_account_id: StrictInt | None = Field(default=None, gt=0)
    category_id: StrictInt | None = Field(default=None, gt=0)
    note: StrictStr = Field(default="", max_length=255)
    remember_merchant: StrictBool = False
    remember_transfer: StrictBool = False


class ImportCommitRequest(APIModel):
    pay_method_mappings: list[PaymentAccountMappingInput] = Field(default_factory=list)
    rows: list[ImportCommitRow] = Field(default_factory=list)


class ImportCommitResponse(APIModel):
    batch_id: StrictInt
    status: Literal["COMMITTED"]
    imported_rows: StrictInt
    skipped_rows: StrictInt


class ImportBatchOut(APIModel):
    batch_id: StrictInt
    source: ImportSource
    filename: str
    status: ImportStatus
    total_rows: StrictInt
    invalid_rows: StrictInt
    imported_rows: StrictInt
    skipped_rows: StrictInt
    expires_at: datetime
    created_at: datetime
    committed_at: datetime | None
    rolled_back_at: datetime | None


class ImportBatchListResponse(APIModel):
    items: list[ImportBatchOut]


class ImportRollbackResponse(APIModel):
    batch_id: StrictInt
    status: Literal["ROLLED_BACK"]
    deleted_rows: StrictInt
