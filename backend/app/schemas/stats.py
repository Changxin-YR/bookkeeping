from __future__ import annotations

from typing import Literal

from pydantic import StrictInt, StrictStr

from app.schemas.common import APIModel


class CategoryMonthlyStat(APIModel):
    category_l1_id: int
    category_l1_name: str
    is_archived: bool
    gross_expense_cents: int
    refund_cents: int
    net_expense_cents: int


class MonthlyStatsResponse(APIModel):
    month: StrictStr
    gross_expense_cents: StrictInt
    refund_cents: StrictInt
    net_expense_cents: StrictInt
    income_cents: StrictInt
    balance_cents: StrictInt
    categories: list[CategoryMonthlyStat]


class TrendPoint(APIModel):
    month: StrictStr
    gross_expense_cents: StrictInt
    refund_cents: StrictInt
    net_expense_cents: StrictInt
    income_cents: StrictInt
    balance_cents: StrictInt


class TrendResponse(APIModel):
    months: list[TrendPoint]


BudgetStatus = Literal["UNSET", "NORMAL", "WARNING", "OVER"]
