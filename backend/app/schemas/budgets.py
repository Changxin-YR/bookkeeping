from __future__ import annotations

from pydantic import Field, StrictInt, StrictStr

from app.schemas.common import APIModel, MAX_AMOUNT_CENTS
from app.schemas.stats import BudgetStatus


class BudgetItem(APIModel):
    month: StrictStr
    category_l1_id: int | None
    category_l1_name: str | None
    is_archived: bool
    budget_cents: int | None
    spent_cents: StrictInt
    remaining_cents: int | None
    usage_percent: float | None
    status: BudgetStatus


class BudgetResponse(APIModel):
    month: StrictStr
    total: BudgetItem
    categories: list[BudgetItem]


class BudgetUpsertRequest(APIModel):
    month: StrictStr
    category_l1_id: StrictInt | None = Field(..., gt=0)
    amount_cents: StrictInt | None = Field(..., gt=0, le=MAX_AMOUNT_CENTS)


class BudgetCopyPreviousRequest(APIModel):
    month: StrictStr

