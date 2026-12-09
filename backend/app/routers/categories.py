from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError, duplicate, not_found
from app.models import Category, Transaction, User
from app.routers.auth import get_current_user
from app.schemas.categories import CategoryCreate, CategoryListResponse, CategoryOut, CategoryUpdate

router = APIRouter(prefix="/categories")


def _is_unique_violation(exc: IntegrityError) -> bool:
    return getattr(exc.orig, "sqlstate", None) == "23505"


def _category_out(category: Category, has_transactions: bool, children: list[CategoryOut] | None = None) -> CategoryOut:
    return CategoryOut(
        id=category.id,
        parent_id=category.parent_id,
        level=category.level,
        name=category.name,
        flow_type=category.flow_type,
        sort_order=category.sort_order,
        is_system=category.is_system,
        is_archived=category.is_archived,
        has_transactions=has_transactions,
        children=children or [],
    )


def _category_has_transactions(db: Session, user_id: int, category_id: int) -> bool:
    return bool(db.scalar(select(exists(select(Transaction.id).where(
        Transaction.user_id == user_id,
        Transaction.category_id == category_id,
    )))))


@router.get("", response_model=CategoryListResponse)
def list_categories(
    flow_type: str | None = Query(None, pattern="^(EXPENSE|INCOME)$"),
    include_archived: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CategoryListResponse:
    conditions = [Category.user_id == current_user.id]
    if flow_type is not None:
        conditions.append(Category.flow_type == flow_type)
    if not include_archived:
        conditions.append(Category.is_archived.is_(False))
    has_transactions = exists(select(Transaction.id).where(
        Transaction.user_id == current_user.id,
        Transaction.category_id == Category.id,
    ))
    rows = db.execute(
        select(Category, has_transactions.label("has_transactions"))
        .where(*conditions)
        .order_by(Category.level, Category.sort_order, Category.id)
    ).all()
    child_rows: dict[int, list[tuple[Category, bool]]] = defaultdict(list)
    parents: list[tuple[Category, bool]] = []
    for category, has_tx in rows:
        if category.level == 1:
            parents.append((category, bool(has_tx)))
        else:
            child_rows[category.parent_id].append((category, bool(has_tx)))
    items = [
        _category_out(
            parent,
            parent_has_tx,
            [_category_out(child, child_has_tx) for child, child_has_tx in child_rows.get(parent.id, [])],
        )
        for parent, parent_has_tx in parents
    ]
    return CategoryListResponse(items=items)


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(
    data: CategoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CategoryOut:
    level = 1 if data.parent_id is None else 2
    if data.parent_id is not None:
        parent = db.scalar(select(Category).where(
            Category.id == data.parent_id,
            Category.user_id == current_user.id,
        ))
        if parent is None:
            raise not_found("category", data.parent_id)
        if parent.is_archived:
            raise AppError(409, "RESOURCE_ARCHIVED", detail={"resource": "category", "id": parent.id})
        if parent.level != 1:
            raise AppError(422, "VALIDATION_ERROR", detail=[{"field": "parent_id", "message": "父分类必须是一级分类"}])
        if parent.flow_type != data.flow_type:
            raise AppError(400, "CATEGORY_FLOW_MISMATCH", detail={"flow_type": data.flow_type, "parent_id": parent.id})
    category = Category(
        user_id=current_user.id,
        parent_id=data.parent_id,
        level=level,
        name=data.name,
        flow_type=data.flow_type,
        sort_order=data.sort_order,
        is_system=False,
        is_archived=False,
    )
    db.add(category)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _is_unique_violation(exc):
            raise duplicate() from exc
        raise
    db.refresh(category)
    return _category_out(category, False)


@router.patch("/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: int,
    data: CategoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CategoryOut:
    category = db.scalar(select(Category).where(Category.id == category_id, Category.user_id == current_user.id))
    if category is None:
        raise not_found("category", category_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(category, field, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _is_unique_violation(exc):
            raise duplicate() from exc
        raise
    db.refresh(category)
    return _category_out(category, _category_has_transactions(db, current_user.id, category.id))


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(
    category_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    category = db.scalar(select(Category).where(Category.id == category_id, Category.user_id == current_user.id))
    if category is None:
        raise not_found("category", category_id)
    if category.level == 1:
        child_count = db.scalar(select(func.count(Category.id)).where(
            Category.user_id == current_user.id,
            Category.parent_id == category.id,
        ))
        if child_count:
            raise AppError(409, "CATEGORY_HAS_CHILDREN", detail={"child_count": int(child_count)})
    transaction_count = db.scalar(select(func.count(Transaction.id)).where(
        Transaction.user_id == current_user.id,
        Transaction.category_id == category_id,
    ))
    if transaction_count:
        raise AppError(409, "CATEGORY_IN_USE", detail={"transaction_count": int(transaction_count)})
    db.delete(category)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
