from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.routers.auth import get_current_user
from app.schemas.budgets import BudgetCopyPreviousRequest, BudgetItem, BudgetResponse, BudgetUpsertRequest
from app.services.stats import copy_previous_budgets, list_budgets, upsert_budget

router = APIRouter(prefix="/budgets")


@router.get("", response_model=BudgetResponse)
def get_budgets(
    month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> BudgetResponse:
    return list_budgets(db, current_user, month)


@router.put("", response_model=BudgetItem)
def put_budget(
    data: BudgetUpsertRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> BudgetItem:
    return upsert_budget(
        db,
        current_user,
        data.month,
        data.category_l1_id,
        data.amount_cents,
    )


@router.post("/copy-previous", response_model=BudgetResponse)
def post_copy_previous(
    data: BudgetCopyPreviousRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> BudgetResponse:
    return copy_previous_budgets(db, current_user, data.month)
