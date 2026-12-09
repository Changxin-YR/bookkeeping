from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.errors import AppError, not_found
from app.models import Account, Category, IdempotencyKey, Transaction, User
from app.schemas.transactions import (
    BatchCategoryRequest,
    TransactionCreate,
    TransactionListResponse,
    TransactionOut,
    TransactionUpdate,
)


UTC8 = timezone(timedelta(hours=8))
_IDEMPOTENCY_SCOPE = "transactions:create"


def _validation_error(detail: Any) -> AppError:
    return AppError(422, "VALIDATION_ERROR", detail=detail)


def _resource_archived(resource: str, resource_id: int) -> AppError:
    return AppError(409, "RESOURCE_ARCHIVED", detail={"resource": resource, "id": resource_id})


def normalize_idempotency_key(value: str | None) -> str | None:
    if value is None:
        return None
    key = value.strip()
    if not key or len(key) > 64:
        raise _validation_error([{"field": "Idempotency-Key", "message": "幂等键长度必须为 1 到 64 个字符"}])
    return key


def _jsonable_request(data: TransactionCreate) -> dict[str, Any]:
    return data.model_dump(mode="json")


def request_hash(data: TransactionCreate) -> str:
    payload = json.dumps(
        _jsonable_request(data),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return sha256(payload.encode("utf-8")).hexdigest()


def _cached_response(
    existing: IdempotencyKey,
    expected_hash: str,
) -> tuple[int, dict[str, Any]]:
    if existing.request_hash != expected_hash:
        raise AppError(409, "IDEMPOTENCY_KEY_REUSED")
    return int(existing.response_status), dict(existing.response_body)


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC8)
    return value


def _transaction_values(tx: Transaction) -> dict[str, Any]:
    return {
        "tx_type": tx.tx_type,
        "amount_cents": tx.amount_cents,
        "account_id": tx.account_id,
        "to_account_id": tx.to_account_id,
        "category_id": tx.category_id,
        "occurred_at": tx.occurred_at,
        "merchant": tx.merchant,
        "note": tx.note,
        "refund_of_transaction_id": tx.refund_of_transaction_id,
    }


def _values_from_update(old: Transaction, data: TransactionUpdate) -> dict[str, Any]:
    values = _transaction_values(old)
    updates = data.model_dump(exclude_unset=True)
    values.update(updates)

    if updates.get("merchant", object()) is None:
        values["merchant"] = ""
    if updates.get("note", object()) is None:
        values["note"] = ""

    if "tx_type" in updates:
        tx_type = updates["tx_type"]
        if tx_type == "TRANSFER" and "category_id" not in updates:
            values["category_id"] = None
        elif tx_type in {"EXPENSE", "INCOME", "REFUND"} and "to_account_id" not in updates:
            values["to_account_id"] = None
        if tx_type != "REFUND" and "refund_of_transaction_id" not in updates:
            values["refund_of_transaction_id"] = None

    values["occurred_at"] = _aware(values["occurred_at"])
    return values


def _values_from_create(data: TransactionCreate) -> dict[str, Any]:
    values = _jsonable_request(data)
    values["occurred_at"] = _aware(data.occurred_at)
    return values


def balance_deltas(values: dict[str, Any] | Transaction) -> dict[int, int]:
    if isinstance(values, Transaction):
        values = _transaction_values(values)
    amount = int(values["amount_cents"])
    account_id = int(values["account_id"])
    tx_type = values["tx_type"]
    if tx_type == "EXPENSE":
        return {account_id: -amount}
    if tx_type in {"INCOME", "REFUND"}:
        return {account_id: amount}
    to_account_id = int(values["to_account_id"])
    deltas = {account_id: -amount}
    deltas[to_account_id] = deltas.get(to_account_id, 0) + amount
    return {key: value for key, value in deltas.items() if value}


def _lock_accounts(db: Session, user_id: int, account_ids: set[int]) -> dict[int, Account]:
    ordered_ids = sorted(account_ids)
    statement = (
        select(Account)
        .where(Account.user_id == user_id, Account.id.in_(ordered_ids))
        .order_by(Account.id.asc())
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    accounts = db.scalars(statement).all()
    by_id = {account.id: account for account in accounts}
    for account_id in ordered_ids:
        if account_id not in by_id:
            raise not_found("account", account_id)
    return by_id


def _validate_and_lock(
    db: Session,
    user_id: int,
    values: dict[str, Any],
    old: Transaction | None,
) -> dict[int, Account]:
    tx_type = values["tx_type"]
    amount = values["amount_cents"]
    account_id = values["account_id"]
    to_account_id = values["to_account_id"]
    category_id = values["category_id"]

    if tx_type not in {"EXPENSE", "INCOME", "REFUND", "TRANSFER"}:
        raise _validation_error([{"field": "tx_type", "message": "流水类型无效"}])
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        raise _validation_error([{"field": "amount_cents", "message": "金额必须为正整数分"}])
    if not isinstance(account_id, int) or isinstance(account_id, bool) or account_id <= 0:
        raise _validation_error([{"field": "account_id", "message": "账户无效"}])

    if tx_type == "TRANSFER":
        if to_account_id is None or to_account_id == account_id:
            raise _validation_error([{"field": "to_account_id", "message": "转账必须指定不同的转入账户"}])
        if category_id is not None:
            raise _validation_error([{"field": "category_id", "message": "转账不能指定分类"}])
    else:
        if to_account_id is not None:
            raise _validation_error([{"field": "to_account_id", "message": "非转账流水不能指定转入账户"}])
        if category_id is None:
            raise _validation_error([{"field": "category_id", "message": "非转账流水必须指定二级分类"}])

    account_ids = {account_id}
    if to_account_id is not None:
        account_ids.add(to_account_id)
    old_account_ids = set()
    if old is not None:
        old_account_ids.add(old.account_id)
        if old.to_account_id is not None:
            old_account_ids.add(old.to_account_id)
        account_ids.update(old_account_ids)
    accounts = _lock_accounts(db, user_id, account_ids)
    for account in accounts.values():
        if account.is_archived and account.id not in old_account_ids:
            raise _resource_archived("account", account.id)

    expected_flow = "EXPENSE" if tx_type in {"EXPENSE", "REFUND"} else "INCOME"
    category = None
    if category_id is not None:
        category = db.scalar(
            select(Category).where(
                Category.user_id == user_id,
                Category.id == category_id,
            )
        )
        if category is None:
            raise not_found("category", category_id)
        if category.level != 2:
            raise _validation_error([{"field": "category_id", "message": "流水必须引用二级分类"}])
        if category.flow_type != expected_flow:
            raise AppError(
                400,
                "CATEGORY_FLOW_MISMATCH",
                detail={"tx_type": tx_type, "category_id": category_id},
            )
        parent = db.scalar(
            select(Category).where(
                Category.user_id == user_id,
                Category.id == category.parent_id,
            )
        )
        category_is_archived = category.is_archived or (parent is not None and parent.is_archived)
        if category_is_archived and (old is None or old.category_id != category.id):
            raise _resource_archived("category", category.id)

    refund_target_id = values.get("refund_of_transaction_id")
    if refund_target_id is not None:
        if tx_type != "REFUND":
            raise _validation_error([{"field": "refund_of_transaction_id", "message": "只有退款流水可以指定原支出"}])
        if old is not None and refund_target_id == old.id:
            raise _validation_error([{"field": "refund_of_transaction_id", "message": "退款不能指向自身"}])
        target = db.scalar(
            select(Transaction).where(
                Transaction.user_id == user_id,
                Transaction.id == refund_target_id,
            )
        )
        if target is None:
            raise not_found("transaction", refund_target_id)
        if target.tx_type != "EXPENSE":
            raise _validation_error([{"field": "refund_of_transaction_id", "message": "退款只能指向支出流水"}])

    values["occurred_at"] = _aware(values["occurred_at"])
    values["merchant"] = values.get("merchant") or ""
    values["note"] = values.get("note") or ""
    if tx_type == "REFUND" and refund_target_id is not None:
        values["refund_target_type"] = "EXPENSE"
    else:
        values["refund_of_transaction_id"] = None
        values["refund_target_type"] = None
    return accounts


def _set_transaction_fields(tx: Transaction, values: dict[str, Any], *, source: str | None = None) -> None:
    tx.tx_type = values["tx_type"]
    tx.amount_cents = values["amount_cents"]
    tx.account_id = values["account_id"]
    tx.to_account_id = values["to_account_id"]
    tx.category_id = values["category_id"]
    tx.occurred_at = values["occurred_at"]
    tx.merchant = values["merchant"]
    tx.note = values["note"]
    if source is not None:
        tx.source = source
    tx.refund_of_transaction_id = values.get("refund_of_transaction_id")
    tx.refund_target_type = values.get("refund_target_type")
    tx.updated_at = datetime.now(timezone.utc)


def _transaction_detail_statement(user_id: int):
    to_account = aliased(Account)
    category = aliased(Category)
    category_l1 = aliased(Category)
    statement = (
        select(Transaction, Account, to_account, category, category_l1)
        .join(
            Account,
            and_(
                Account.user_id == user_id,
                Account.id == Transaction.account_id,
            ),
        )
        .outerjoin(
            to_account,
            and_(
                to_account.user_id == user_id,
                to_account.id == Transaction.to_account_id,
            ),
        )
        .outerjoin(
            category,
            and_(
                category.user_id == user_id,
                category.id == Transaction.category_id,
            ),
        )
        .outerjoin(
            category_l1,
            and_(
                category_l1.user_id == user_id,
                category_l1.id == category.parent_id,
            ),
        )
    )
    return statement


def _serialize_transaction_row(row: Any) -> dict[str, Any]:
    tx, account, to_account, category, category_l1 = row
    occurred_at = _aware(tx.occurred_at).astimezone(UTC8)
    return {
        "id": tx.id,
        "tx_type": tx.tx_type,
        "amount_cents": tx.amount_cents,
        "account_id": tx.account_id,
        "account_name": account.name,
        "account_is_archived": account.is_archived,
        "to_account_id": tx.to_account_id,
        "to_account_name": to_account.name if to_account is not None else None,
        "category_id": tx.category_id,
        "category_name": category.name if category is not None else None,
        "category_is_archived": category.is_archived if category is not None else None,
        "category_l1_id": category_l1.id if category_l1 is not None else None,
        "category_l1_name": category_l1.name if category_l1 is not None else None,
        "occurred_at": occurred_at,
        "merchant": tx.merchant,
        "note": tx.note,
        "source": tx.source,
        "import_batch_id": tx.import_batch_id,
        "refund_of_transaction_id": tx.refund_of_transaction_id,
    }


def _transaction_response(row: Any) -> dict[str, Any]:
    return TransactionOut.model_validate(_serialize_transaction_row(row)).model_dump(mode="json")


def _load_transaction_response(db: Session, user_id: int, transaction_id: int) -> dict[str, Any]:
    row = db.execute(
        _transaction_detail_statement(user_id).where(
            Transaction.user_id == user_id,
            Transaction.id == transaction_id,
        )
    ).one()
    return _transaction_response(row)


def create_transaction(
    db: Session,
    current_user: User,
    data: TransactionCreate,
    idempotency_key: str | None,
) -> tuple[int, dict[str, Any]]:
    key = normalize_idempotency_key(idempotency_key)
    body_hash = request_hash(data)
    if key is not None:
        existing = db.scalar(
            select(IdempotencyKey)
            .where(
                IdempotencyKey.user_id == current_user.id,
                IdempotencyKey.scope == _IDEMPOTENCY_SCOPE,
                IdempotencyKey.idem_key == key,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if existing is not None:
            return _cached_response(existing, body_hash)

    values = _values_from_create(data)
    accounts = _validate_and_lock(db, current_user.id, values, None)
    tx = Transaction(
        user_id=current_user.id,
        source="MANUAL",
        **{key: values[key] for key in (
            "tx_type",
            "amount_cents",
            "account_id",
            "to_account_id",
            "category_id",
            "occurred_at",
            "merchant",
            "note",
            "refund_of_transaction_id",
            "refund_target_type",
        )},
    )
    db.add(tx)
    db.flush()
    body = _load_transaction_response(db, current_user.id, tx.id)

    if key is not None:
        db.add(
            IdempotencyKey(
                user_id=current_user.id,
                scope=_IDEMPOTENCY_SCOPE,
                idem_key=key,
                request_hash=body_hash,
                response_status=201,
                response_body=body,
            )
        )
    deltas = balance_deltas(values)
    for account_id, delta in deltas.items():
        accounts[account_id].current_balance_cents += delta
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if key is not None:
            existing = db.scalar(
                select(IdempotencyKey).where(
                    IdempotencyKey.user_id == current_user.id,
                    IdempotencyKey.scope == _IDEMPOTENCY_SCOPE,
                    IdempotencyKey.idem_key == key,
                )
            )
            if existing is not None:
                return _cached_response(existing, body_hash)
        raise
    return 201, body


def get_transaction(db: Session, current_user: User, transaction_id: int) -> dict[str, Any]:
    row = db.execute(
        _transaction_detail_statement(current_user.id).where(
            Transaction.user_id == current_user.id,
            Transaction.id == transaction_id,
        )
    ).one_or_none()
    if row is None:
        raise not_found("transaction", transaction_id)
    return _transaction_response(row)


def update_transaction(
    db: Session,
    current_user: User,
    transaction_id: int,
    data: TransactionUpdate,
) -> dict[str, Any]:
    tx = db.scalar(
        select(Transaction)
        .where(
            Transaction.user_id == current_user.id,
            Transaction.id == transaction_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if tx is None:
        raise not_found("transaction", transaction_id)
    old_values = _transaction_values(tx)
    values = _values_from_update(tx, data)
    accounts = _validate_and_lock(db, current_user.id, values, tx)
    old_deltas = balance_deltas(old_values)
    new_deltas = balance_deltas(values)
    for account_id in accounts:
        accounts[account_id].current_balance_cents += new_deltas.get(account_id, 0) - old_deltas.get(account_id, 0)
    _set_transaction_fields(tx, values)
    db.commit()
    return _load_transaction_response(db, current_user.id, transaction_id)


def delete_transaction(db: Session, current_user: User, transaction_id: int) -> None:
    tx = db.scalar(
        select(Transaction)
        .where(
            Transaction.user_id == current_user.id,
            Transaction.id == transaction_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if tx is None:
        raise not_found("transaction", transaction_id)
    values = _transaction_values(tx)
    deltas = balance_deltas(values)
    accounts = _lock_accounts(db, current_user.id, set(deltas))
    for account_id, delta in deltas.items():
        accounts[account_id].current_balance_cents -= delta
    db.delete(tx)
    db.commit()


def list_transactions(
    db: Session,
    current_user: User,
    *,
    month: str | None,
    tx_type: str | None,
    category_l1_id: int | None,
    category_id: int | None,
    account_id: int | None,
    keyword: str | None,
    import_batch_id: int | None,
    page: int,
    page_size: int,
) -> TransactionListResponse:
    from app.services.stats import aggregate_scope, build_tx_scope

    scope = build_tx_scope(
        current_user.id,
        month=month,
        tx_type=tx_type,
        category_l1_id=category_l1_id,
        category_id=category_id,
        account_id=account_id,
        keyword=keyword,
        import_batch_id=import_batch_id,
    )
    total = db.scalar(select(func.count(Transaction.id)).where(*scope.conditions)) or 0
    aggregate = aggregate_scope(db, scope)
    rows = db.execute(
        _transaction_detail_statement(current_user.id)
        .where(*scope.conditions)
        .order_by(Transaction.occurred_at.desc(), Transaction.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return TransactionListResponse(
        total=int(total),
        scope_net_expense_cents=aggregate.net_expense_cents,
        scope_income_cents=aggregate.income_cents,
        items=[TransactionOut.model_validate(_serialize_transaction_row(row)) for row in rows],
    )


def batch_update_category(
    db: Session,
    current_user: User,
    data: BatchCategoryRequest,
) -> int:
    transaction_ids = sorted(set(data.transaction_ids))
    category = db.scalar(
        select(Category).where(
            Category.user_id == current_user.id,
            Category.id == data.category_id,
        )
    )
    if category is None:
        raise not_found("category", data.category_id)
    if category.level != 2 or category.flow_type not in {"EXPENSE", "INCOME"}:
        raise AppError(
            400,
            "CATEGORY_FLOW_MISMATCH",
            detail={"category_id": data.category_id},
        )
    parent = db.scalar(
        select(Category).where(
            Category.user_id == current_user.id,
            Category.id == category.parent_id,
        )
    )
    if category.is_archived or (parent is not None and parent.is_archived):
        raise _resource_archived("category", category.id)

    rows = db.scalars(
        select(Transaction)
        .where(
            Transaction.user_id == current_user.id,
            Transaction.id.in_(transaction_ids),
        )
        .order_by(Transaction.id.asc())
        .with_for_update()
    ).all()
    by_id = {tx.id: tx for tx in rows}
    missing = [transaction_id for transaction_id in transaction_ids if transaction_id not in by_id]
    if missing:
        raise not_found("transaction", missing[0])
    for tx in rows:
        expected_flow = "EXPENSE" if tx.tx_type in {"EXPENSE", "REFUND"} else "INCOME"
        if tx.tx_type == "TRANSFER" or category.flow_type != expected_flow:
            raise AppError(
                400,
                "CATEGORY_FLOW_MISMATCH",
                detail={"tx_type": tx.tx_type, "category_id": category.id},
            )
    for tx in rows:
        tx.category_id = category.id
        tx.updated_at = datetime.now(timezone.utc)
    db.commit()
    return len(rows)

