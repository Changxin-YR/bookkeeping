from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.routers.auth import get_current_user
from app.schemas.stats import MonthlyStatsResponse, TrendResponse
from app.services.stats import monthly_stats, trend_stats

router = APIRouter(prefix="/stats")


@router.get("/monthly", response_model=MonthlyStatsResponse)
def get_monthly_stats(
    month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MonthlyStatsResponse:
    return monthly_stats(db, current_user.id, month)


@router.get("/trend", response_model=TrendResponse)
def get_trend_stats(
    months: Literal[6, 12] = Query(default=6),
    end_month: str | None = Query(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TrendResponse:
    return trend_stats(db, current_user.id, months, end_month)
