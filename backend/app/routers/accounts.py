from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError, duplicate, not_found
from app.models import Account, Transaction, User
from app.routers.auth import get_current_user
from app.schemas.accounts import AccountCreate, AccountListResponse, AccountOut, AccountUpdate

router = APIRouter(prefix="/accounts")


def _account_out(account: Account, has_transactions: bool) -> AccountOut:
    return AccountOut(
        id=account.id,
        name=account.name,
        account_type=account.account_type,
        initial_balance_cents=account.initial_balance_cents,
        current_balance_cents=account.current_balance_cents,
        is_archived=account.is_archived,
        has_transactions=has_transactions,
    )


def _is_unique_violation(exc: IntegrityError) -> bool:
    return getattr(exc.orig, "sqlstate", None) == "23505"


@router.get("", response_model=AccountListResponse)
def list_accounts(
    include_archived: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AccountListResponse:
    account_filter = Account.user_id == current_user.id
    total_balance = db.scalar(
        select(func.coalesce(func.sum(Account.current_balance_cents), 0)).where(account_filter)
    )
    active_balance = db.scalar(
        select(func.coalesce(func.sum(Account.current_balance_cents), 0)).where(
            account_filter,
            Account.is_archived.is_(False),
        )
    )
    has_transactions = exists(
        select(Transaction.id).where(
            Transaction.user_id == current_user.id,
            or_(Transaction.account_id == Account.id, Transaction.to_account_id == Account.id),
        )
    )
    statement = select(Account, has_transactions.label("has_transactions")).where(account_filter)
    if not include_archived:
        statement = statement.where(Account.is_archived.is_(False))
    statement = statement.order_by(Account.id)
    rows = db.execute(statement).all()
    return AccountListResponse(
        total_balance_cents=int(total_balance or 0),
        active_balance_cents=int(active_balance or 0),
        items=[_account_out(account, bool(has_tx)) for account, has_tx in rows],
    )


@router.post("", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
def create_account(
    data: AccountCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AccountOut:
    account = Account(
        user_id=current_user.id,
        name=data.name,
        account_type=data.account_type,
        initial_balance_cents=data.initial_balance_cents,
        current_balance_cents=data.initial_balance_cents,
        is_archived=False,
    )
    db.add(account)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _is_unique_violation(exc):
            raise duplicate() from exc
        raise
    db.refresh(account)
    return _account_out(account, False)


@router.patch("/{account_id}", response_model=AccountOut)
def update_account(
    account_id: int,
    data: AccountUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AccountOut:
    account = db.scalar(select(Account).where(Account.id == account_id, Account.user_id == current_user.id))
    if account is None:
        raise not_found("account", account_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(account, field, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _is_unique_violation(exc):
            raise duplicate() from exc
        raise
    db.refresh(account)
    has_tx = db.scalar(
        select(exists(select(Transaction.id).where(
            Transaction.user_id == current_user.id,
            or_(Transaction.account_id == account.id, Transaction.to_account_id == account.id),
        )))
    )
    return _account_out(account, bool(has_tx))


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    account_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    account = db.scalar(select(Account).where(Account.id == account_id, Account.user_id == current_user.id))
    if account is None:
        raise not_found("account", account_id)
    transaction_count = db.scalar(
        select(func.count(Transaction.id)).where(
            Transaction.user_id == current_user.id,
            or_(Transaction.account_id == account_id, Transaction.to_account_id == account_id),
        )
    )
    if transaction_count:
        raise AppError(409, "ACCOUNT_IN_USE", detail={"transaction_count": int(transaction_count)})
    db.delete(account)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
