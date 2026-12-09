from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.routers.auth import get_current_user
from app.schemas.transactions import (
    BatchCategoryRequest,
    BatchCategoryResponse,
    TransactionCreate,
    TransactionListResponse,
    TransactionOut,
    TransactionUpdate,
)
from app.services.ledger import (
    batch_update_category,
    create_transaction,
    delete_transaction,
    get_transaction,
    list_transactions,
    update_transaction,
)

router = APIRouter(prefix="/transactions")


@router.get("", response_model=TransactionListResponse)
def get_transactions(
    month: str | None = Query(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    tx_type: Literal["EXPENSE", "INCOME", "REFUND", "TRANSFER"] | None = None,
    category_l1_id: int | None = Query(default=None, gt=0),
    category_id: int | None = Query(default=None, gt=0),
    account_id: int | None = Query(default=None, gt=0),
    keyword: str | None = Query(default=None, max_length=128),
    import_batch_id: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=1000),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TransactionListResponse:
    return list_transactions(
        db,
        current_user,
        month=month,
        tx_type=tx_type,
        category_l1_id=category_l1_id,
        category_id=category_id,
        account_id=account_id,
        keyword=keyword,
        import_batch_id=import_batch_id,
        page=page,
        page_size=page_size,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def post_transaction(
    data: TransactionCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    response_status, body = create_transaction(db, current_user, data, idempotency_key)
    return JSONResponse(status_code=response_status, content=body)


@router.get("/{transaction_id}", response_model=TransactionOut)
def get_single_transaction(
    transaction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TransactionOut:
    return TransactionOut.model_validate(get_transaction(db, current_user, transaction_id))


@router.put("/{transaction_id}", response_model=TransactionOut)
def put_transaction(
    transaction_id: int,
    data: TransactionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TransactionOut:
    body = update_transaction(db, current_user, transaction_id, data)
    return TransactionOut.model_validate(body)


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_transaction(
    transaction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    delete_transaction(db, current_user, transaction_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/batch-category", response_model=BatchCategoryResponse)
def post_batch_category(
    data: BatchCategoryRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> BatchCategoryResponse:
    updated_count = batch_update_category(db, current_user, data)
    return BatchCategoryResponse(updated_count=updated_count)
