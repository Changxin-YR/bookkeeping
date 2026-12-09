from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import re
from typing import Any

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.errors import AppError, not_found
from app.models import Budget, Category, Transaction, User
from app.schemas.budgets import BudgetItem, BudgetResponse
from app.schemas.stats import (
    CategoryMonthlyStat,
    MonthlyStatsResponse,
    TrendPoint,
    TrendResponse,
)


UTC8 = timezone(timedelta(hours=8))
_MONTH_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


@dataclass(frozen=True)
class TransactionScope:
    user_id: int
    month: str | None
    conditions: tuple[Any, ...]

    def statement(self):
        return select(Transaction).where(*self.conditions)


@dataclass(frozen=True)
class ScopeAggregate:
    gross_expense_cents: int
    refund_cents: int
    net_expense_cents: int
    income_cents: int


def _validation_error(detail: Any) -> AppError:
    return AppError(422, "VALIDATION_ERROR", detail=detail)


def parse_month(value: str) -> str:
    if not isinstance(value, str) or _MONTH_PATTERN.fullmatch(value) is None:
        raise _validation_error([{"field": "month", "message": "月份必须为 YYYY-MM"}])
    if int(value[:4]) == 0:
        raise _validation_error([{"field": "month", "message": "月份年份必须有效"}])
    return value


def month_bounds(month: str) -> tuple[datetime, datetime]:
    parsed = parse_month(month)
    year, month_number = (int(part) for part in parsed.split("-"))
    start = datetime(year, month_number, 1, tzinfo=UTC8)
    if month_number == 12:
        next_start = datetime(year + 1, 1, 1, tzinfo=UTC8)
    else:
        next_start = datetime(year, month_number + 1, 1, tzinfo=UTC8)
    return start, next_start


def previous_month(month: str) -> str:
    parsed = parse_month(month)
    year, month_number = (int(part) for part in parsed.split("-"))
    if month_number == 1:
        return f"{year - 1:04d}-12"
    return f"{year:04d}-{month_number - 1:02d}"


def _current_month() -> str:
    return datetime.now(UTC8).strftime("%Y-%m")


def build_tx_scope(
    user_id: int,
    month: str | None = None,
    tx_type: str | None = None,
    category_l1_id: int | None = None,
    category_id: int | None = None,
    account_id: int | None = None,
    keyword: str | None = None,
    import_batch_id: int | None = None,
) -> TransactionScope:
    conditions: list[Any] = [Transaction.user_id == user_id]
    normalized_month = None
    if month is not None:
        normalized_month = parse_month(month)
        start, next_start = month_bounds(normalized_month)
        conditions.extend([
            Transaction.occurred_at >= start,
            Transaction.occurred_at < next_start,
        ])
    if tx_type is not None:
        if tx_type not in {"EXPENSE", "INCOME", "REFUND", "TRANSFER"}:
            raise _validation_error([{"field": "tx_type", "message": "流水类型无效"}])
        conditions.append(Transaction.tx_type == tx_type)
    if category_l1_id is not None:
        conditions.append(
            Transaction.category_id.in_(
                select(Category.id).where(
                    Category.user_id == user_id,
                    Category.level == 2,
                    Category.parent_id == category_l1_id,
                )
            )
        )
    if category_id is not None:
        conditions.append(Transaction.category_id == category_id)
    if account_id is not None:
        conditions.append(or_(Transaction.account_id == account_id, Transaction.to_account_id == account_id))
    if keyword is not None and keyword.strip():
        pattern = f"%{keyword.strip()}%"
        conditions.append(or_(Transaction.merchant.ilike(pattern), Transaction.note.ilike(pattern)))
    if import_batch_id is not None:
        conditions.append(Transaction.import_batch_id == import_batch_id)
    return TransactionScope(user_id=user_id, month=normalized_month, conditions=tuple(conditions))


def aggregate_scope(db: Session, scope: TransactionScope) -> ScopeAggregate:
    gross_expression = case((Transaction.tx_type == "EXPENSE", Transaction.amount_cents), else_=0)
    refund_expression = case((Transaction.tx_type == "REFUND", Transaction.amount_cents), else_=0)
    income_expression = case((Transaction.tx_type == "INCOME", Transaction.amount_cents), else_=0)
    row = db.execute(
        select(
            func.coalesce(func.sum(gross_expression), 0),
            func.coalesce(func.sum(refund_expression), 0),
            func.coalesce(func.sum(income_expression), 0),
        ).where(*scope.conditions)
    ).one()
    gross, refund, income = (int(value or 0) for value in row)
    return ScopeAggregate(
        gross_expense_cents=gross,
        refund_cents=refund,
        net_expense_cents=gross - refund,
        income_cents=income,
    )


def _category_aggregates(db: Session, scope: TransactionScope) -> list[CategoryMonthlyStat]:
    category = aliased(Category)
    category_l1 = aliased(Category)
    gross_expression = case((Transaction.tx_type == "EXPENSE", Transaction.amount_cents), else_=0)
    refund_expression = case((Transaction.tx_type == "REFUND", Transaction.amount_cents), else_=0)
    rows = db.execute(
        select(
            category_l1.id,
            category_l1.name,
            category_l1.is_archived,
            func.coalesce(func.sum(gross_expression), 0),
            func.coalesce(func.sum(refund_expression), 0),
        )
        .select_from(Transaction)
        .join(
            category,
            and_(
                category.user_id == scope.user_id,
                category.id == Transaction.category_id,
            ),
        )
        .join(
            category_l1,
            and_(
                category_l1.user_id == scope.user_id,
                category_l1.id == category.parent_id,
            ),
        )
        .where(
            *scope.conditions,
            Transaction.tx_type.in_(("EXPENSE", "REFUND")),
        )
        .group_by(category_l1.id, category_l1.name, category_l1.is_archived)
        .order_by(category_l1.id.asc())
    ).all()
    result: list[CategoryMonthlyStat] = []
    for category_id, name, is_archived, gross, refund in rows:
        gross_value = int(gross or 0)
        refund_value = int(refund or 0)
        result.append(
            CategoryMonthlyStat(
                category_l1_id=category_id,
                category_l1_name=name,
                is_archived=bool(is_archived),
                gross_expense_cents=gross_value,
                refund_cents=refund_value,
                net_expense_cents=gross_value - refund_value,
            )
        )
    return result


def monthly_stats(db: Session, user_id: int, month: str) -> MonthlyStatsResponse:
    normalized_month = parse_month(month)
    scope = build_tx_scope(user_id, month=normalized_month)
    aggregate = aggregate_scope(db, scope)
    return MonthlyStatsResponse(
        month=normalized_month,
        gross_expense_cents=aggregate.gross_expense_cents,
        refund_cents=aggregate.refund_cents,
        net_expense_cents=aggregate.net_expense_cents,
        income_cents=aggregate.income_cents,
        balance_cents=aggregate.income_cents - aggregate.net_expense_cents,
        categories=_category_aggregates(db, scope),
    )


def trend_stats(db: Session, user_id: int, months: int = 6, end_month: str | None = None) -> TrendResponse:
    if months not in {6, 12}:
        raise _validation_error([{"field": "months", "message": "months 只能为 6 或 12"}])
    end = parse_month(end_month) if end_month is not None else _current_month()
    year, month_number = (int(part) for part in end.split("-"))
    points: list[TrendPoint] = []
    for offset in range(months - 1, -1, -1):
        month_index = year * 12 + (month_number - 1) - offset
        point_year, point_month_index = divmod(month_index, 12)
        point_month = f"{point_year:04d}-{point_month_index + 1:02d}"
        stats = monthly_stats(db, user_id, point_month)
        points.append(
            TrendPoint(
                month=point_month,
                gross_expense_cents=stats.gross_expense_cents,
                refund_cents=stats.refund_cents,
                net_expense_cents=stats.net_expense_cents,
                income_cents=stats.income_cents,
                balance_cents=stats.balance_cents,
            )
        )
    return TrendResponse(months=points)


def _usage_percent(spent_cents: int, budget_cents: int | None) -> float | None:
    if budget_cents is None:
        return None
    if spent_cents <= 0:
        return 0.0
    scaled = (Decimal(spent_cents * 100) / Decimal(budget_cents)).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )
    return float(scaled)


def _budget_status(spent_cents: int, budget_cents: int | None) -> str:
    if budget_cents is None:
        return "UNSET"
    if spent_cents >= budget_cents:
        return "OVER"
    if spent_cents * 100 >= budget_cents * 80:
        return "WARNING"
    return "NORMAL"


def _budget_item(
    month: str,
    category: Category | None,
    budget_cents: int | None,
    spent_cents: int,
) -> BudgetItem:
    remaining = None if budget_cents is None else budget_cents - spent_cents
    return BudgetItem(
        month=month,
        category_l1_id=category.id if category is not None else None,
        category_l1_name=category.name if category is not None else None,
        is_archived=bool(category.is_archived) if category is not None else False,
        budget_cents=budget_cents,
        spent_cents=spent_cents,
        remaining_cents=remaining,
        usage_percent=_usage_percent(spent_cents, budget_cents),
        status=_budget_status(spent_cents, budget_cents),
    )


def list_budgets(db: Session, current_user: User, month: str) -> BudgetResponse:
    normalized_month = parse_month(month)
    stats = monthly_stats(db, current_user.id, normalized_month)
    budget_rows = db.scalars(
        select(Budget).where(
            Budget.user_id == current_user.id,
            Budget.year_month == normalized_month,
        )
    ).all()
    budgets = {row.category_l1_id: row.amount_cents for row in budget_rows}
    category_spent = {row.category_l1_id: row for row in stats.categories}
    categories = db.scalars(
        select(Category)
        .where(
            Category.user_id == current_user.id,
            Category.level == 1,
            Category.flow_type == "EXPENSE",
        )
        .order_by(Category.id.asc())
    ).all()
    visible_categories: list[Category] = []
    for category in categories:
        if not category.is_archived:
            visible_categories.append(category)
            continue
        if category.id in budgets:
            visible_categories.append(category)
            continue
        activity = category_spent.get(category.id)
        if activity is not None and (
            activity.gross_expense_cents != 0 or activity.refund_cents != 0
        ):
            visible_categories.append(category)
    total = _budget_item(normalized_month, None, budgets.get(None), stats.net_expense_cents)
    items = [
        _budget_item(
            normalized_month,
            category,
            budgets.get(category.id),
            category_spent.get(category.id).net_expense_cents if category.id in category_spent else 0,
        )
        for category in visible_categories
    ]
    return BudgetResponse(month=normalized_month, total=total, categories=items)


def upsert_budget(
    db: Session,
    current_user: User,
    month: str,
    category_l1_id: int | None,
    amount_cents: int | None,
) -> BudgetItem:
    normalized_month = parse_month(month)
    category = None
    if category_l1_id is not None:
        category = db.scalar(
            select(Category).where(
                Category.user_id == current_user.id,
                Category.id == category_l1_id,
            )
        )
        if category is None:
            raise not_found("category", category_l1_id)
        if category.level != 1 or category.flow_type != "EXPENSE":
            raise AppError(
                400,
                "CATEGORY_FLOW_MISMATCH",
                detail={"category_id": category_l1_id},
            )

    existing = db.scalar(
        select(Budget)
        .where(
            Budget.user_id == current_user.id,
            Budget.year_month == normalized_month,
            Budget.category_l1_id == category_l1_id,
        )
        .with_for_update()
    )
    if amount_cents is None:
        if existing is not None:
            db.delete(existing)
    else:
        if amount_cents <= 0:
            raise _validation_error([{"field": "amount_cents", "message": "预算必须为正整数分"}])
        if category is not None and category.is_archived:
            raise AppError(409, "RESOURCE_ARCHIVED", detail={"resource": "category", "id": category.id})
        if existing is None:
            existing = Budget(
                user_id=current_user.id,
                year_month=normalized_month,
                category_l1_id=category_l1_id,
                amount_cents=amount_cents,
            )
            db.add(existing)
        else:
            existing.amount_cents = amount_cents
            existing.updated_at = datetime.now(timezone.utc)
    db.commit()

    stats = monthly_stats(db, current_user.id, normalized_month)
    spent = stats.net_expense_cents
    if category is not None:
        spent = next(
            (
                row.net_expense_cents
                for row in stats.categories
                if row.category_l1_id == category.id
            ),
            0,
        )
    return _budget_item(normalized_month, category, amount_cents, spent)


def copy_previous_budgets(db: Session, current_user: User, month: str) -> BudgetResponse:
    normalized_month = parse_month(month)
    source_month = previous_month(normalized_month)
    source_rows = db.scalars(
        select(Budget)
        .where(
            Budget.user_id == current_user.id,
            Budget.year_month == source_month,
        )
        .order_by(Budget.id.asc())
        .with_for_update()
    ).all()
    if not source_rows:
        raise AppError(
            404,
            "PREVIOUS_MONTH_NO_BUDGET",
            message="上月无任何预算可沿用",
            detail={"previous_month": source_month},
        )

    category_ids = [row.category_l1_id for row in source_rows if row.category_l1_id is not None]
    active_categories = {}
    if category_ids:
        active_categories = {
            category.id: category
            for category in db.scalars(
                select(Category).where(
                    Category.user_id == current_user.id,
                    Category.id.in_(category_ids),
                    Category.level == 1,
                    Category.flow_type == "EXPENSE",
                    Category.is_archived.is_(False),
                )
            ).all()
        }
    copyable_rows = [
        row
        for row in source_rows
        if row.category_l1_id is None or row.category_l1_id in active_categories
    ]
    if not copyable_rows:
        raise AppError(
            404,
            "PREVIOUS_MONTH_NO_BUDGET",
            message="上月无任何预算可沿用",
            detail={"previous_month": source_month},
        )

    target_rows = db.scalars(
        select(Budget)
        .where(
            Budget.user_id == current_user.id,
            Budget.year_month == normalized_month,
        )
        .with_for_update()
    ).all()
    for row in target_rows:
        db.delete(row)
    db.flush()

    for row in copyable_rows:
        db.add(
            Budget(
                user_id=current_user.id,
                year_month=normalized_month,
                category_l1_id=row.category_l1_id,
                amount_cents=row.amount_cents,
            )
        )
    db.commit()
    return list_budgets(db, current_user, normalized_month)

