from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from threading import Lock
from time import monotonic
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.errors import AppError, not_found
from app.models import (
    Account,
    Category,
    IdempotencyKey,
    ImportBatch,
    ImportStagingRow,
    MerchantRule,
    PaymentAccountMapping,
    Transaction,
    TransferAccountMapping,
    User,
)
from app.parsers.alipay import parse_alipay
from app.parsers.base import MAX_FILE_BYTES, ParsedRow, fit_external_id, hash_row, legacy_hash_row
from app.parsers.wechat import parse_wechat
from app.schemas.imports import (
    ImportBatchListResponse,
    ImportBatchOut,
    ImportCommitRequest,
    ImportCommitResponse,
    ImportPreviewResponse,
    ImportRollbackResponse,
    ImportRowOut,
    ImportSummary,
)
from app.services.categorizer import categorize_rows, normalize_merchant


UTC = timezone.utc
PREVIEW_TTL = timedelta(hours=24)
PARSE_TIMEOUT_SECONDS = 15.0
MAX_ACTIVE_PREVIEW_BATCHES = 5
_COMMIT_SCOPE = "imports:commit"
_ROLLBACK_SCOPE = "imports:rollback"
_COUNTER_LOCK = Lock()
_ACTIVE_PREVIEWS: dict[int, int] = defaultdict(int)


def _now() -> datetime:
    return datetime.now(UTC)


def _error(code: str, detail: Any = None, status_code: int = 422, message: str | None = None) -> AppError:
    return AppError(status_code, code, message=message, detail=detail)


def _acquire_preview_slot(user_id: int) -> None:
    with _COUNTER_LOCK:
        active = _ACTIVE_PREVIEWS[user_id]
        if active >= 2:
            raise _error("TOO_MANY_CONCURRENT_IMPORTS", {"max_concurrent": 2}, 429, "当前用户同时进行中的预览解析超过上限")
        _ACTIVE_PREVIEWS[user_id] = active + 1


def _release_preview_slot(user_id: int) -> None:
    with _COUNTER_LOCK:
        active = _ACTIVE_PREVIEWS.get(user_id, 0) - 1
        if active > 0:
            _ACTIVE_PREVIEWS[user_id] = active
        else:
            _ACTIVE_PREVIEWS.pop(user_id, None)


def _request_hash(payload: Any) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return sha256(encoded.encode("utf-8")).hexdigest()


def _normalize_idempotency_key(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    if not normalized or len(normalized) > 64:
        raise _error("VALIDATION_ERROR", [{"field": "Idempotency-Key", "message": "幂等键长度必须为 1 到 64 个字符"}], 422)
    return normalized


def _cached_idempotency(db: Session, user_id: int, scope: str, key: str | None, request_hash: str) -> dict[str, Any] | None:
    if key is None:
        return None
    existing = db.scalar(select(IdempotencyKey).where(IdempotencyKey.user_id == user_id, IdempotencyKey.scope == scope, IdempotencyKey.idem_key == key).with_for_update())
    if existing is None:
        return None
    if existing.request_hash != request_hash:
        raise AppError(409, "IDEMPOTENCY_KEY_REUSED")
    return dict(existing.response_body)


def _save_idempotency(db: Session, user_id: int, scope: str, key: str | None, request_hash: str, response_body: dict[str, Any]) -> None:
    if key is None:
        return
    db.add(IdempotencyKey(user_id=user_id, scope=scope, idem_key=key, request_hash=request_hash, response_status=200, response_body=response_body))


def _row_to_staging(row: ParsedRow, batch_id: int, user_id: int) -> ImportStagingRow:
    return ImportStagingRow(
        user_id=user_id,
        batch_id=batch_id,
        row_index=row.row_index,
        tx_type=row.tx_type,
        amount_cents=row.amount_cents,
        occurred_at=row.occurred_at,
        merchant=row.merchant[:128],
        item_desc=row.item_desc[:255],
        raw_tx_kind=row.raw_tx_kind[:64],
        raw_pay_method=row.raw_pay_method[:128],
        raw_platform_cat=row.raw_platform_cat[:64],
        external_tx_id=fit_external_id(row.external_tx_id),
        parent_external_tx_id=fit_external_id(row.parent_external_tx_id) if row.parent_external_tx_id else None,
        is_hash_id=row.is_hash_id,
        id_collision=row.id_collision,
        suggested_account_id=row.suggested_account_id,
        suggested_to_account_id=row.suggested_to_account_id,
        suggested_category_id=row.suggested_category_id,
        suggested_refund_of_id=row.suggested_refund_of_id,
        suggested_refund_target_type=row.suggested_refund_target_type,
        match_source=row.match_source,
        is_duplicate=row.is_duplicate,
    )


def _summary(rows: list[ImportStagingRow], total_rows: int, invalid_rows: int) -> ImportSummary:
    return ImportSummary(
        total_rows=total_rows,
        invalid_rows=invalid_rows,
        duplicate_rows_hint=sum(row.is_duplicate for row in rows),
        valid_rows=len(rows),
        expense_cents=sum(row.amount_cents for row in rows if row.tx_type == "EXPENSE"),
        income_cents=sum(row.amount_cents for row in rows if row.tx_type == "INCOME"),
        refund_cents=sum(row.amount_cents for row in rows if row.tx_type == "REFUND"),
        transfer_count=sum(row.tx_type == "TRANSFER" for row in rows),
        unconfirmed_count=sum(row.match_source == "UNCONFIRMED" for row in rows),
        collision_count=sum(row.id_collision for row in rows),
    )


def _preview_response(batch: ImportBatch, rows: list[ImportStagingRow], summary: ImportSummary, unmapped_pay_methods: list[str]) -> ImportPreviewResponse:
    return ImportPreviewResponse(
        batch_id=batch.id,
        source=batch.source,
        filename=batch.filename,
        expires_at=batch.expires_at,
        summary=summary,
        unmapped_pay_methods=unmapped_pay_methods,
        rows=[ImportRowOut(staging_id=row.id, row_index=row.row_index, tx_type=row.tx_type, amount_cents=row.amount_cents, occurred_at=row.occurred_at, merchant=row.merchant, item_desc=row.item_desc, raw_tx_kind=row.raw_tx_kind, raw_pay_method=row.raw_pay_method, suggested_account_id=row.suggested_account_id, suggested_to_account_id=row.suggested_to_account_id, suggested_category_id=row.suggested_category_id, match_source=row.match_source, is_duplicate=row.is_duplicate, is_hash_id=row.is_hash_id, id_collision=row.id_collision, parent_external_tx_id=row.parent_external_tx_id) for row in rows],
    )


def _find_existing_external_ids(db: Session, user_id: int, source: str, external_ids: set[str]) -> dict[str, Transaction]:
    if not external_ids:
        return {}
    return {tx.external_tx_id: tx for tx in db.scalars(select(Transaction).where(Transaction.user_id == user_id, Transaction.source == source, Transaction.external_tx_id.in_(external_ids))).all() if tx.external_tx_id is not None}


def preview_import(db: Session, current_user: User, source: str, filename: str, data: bytes) -> ImportPreviewResponse:
    if source not in {"WECHAT", "ALIPAY"}:
        raise _error("VALIDATION_ERROR", [{"field": "source", "message": "平台必须为 WECHAT 或 ALIPAY"}], 422)
    if len(data) > MAX_FILE_BYTES:
        raise _error("FILE_TOO_LARGE", {"max_bytes": MAX_FILE_BYTES}, 413, "账单文件超过 10 MB 限制")
    _acquire_preview_slot(current_user.id)
    try:
        active_previews = db.scalar(
            select(func.count(ImportBatch.id)).where(
                ImportBatch.user_id == current_user.id,
                ImportBatch.status == "PREVIEW",
                ImportBatch.expires_at > _now(),
            )
        ) or 0
        if active_previews >= MAX_ACTIVE_PREVIEW_BATCHES:
            raise _error(
                "TOO_MANY_PREVIEW_BATCHES",
                {"max_active_previews": MAX_ACTIVE_PREVIEW_BATCHES},
                429,
            )
        deadline = monotonic() + PARSE_TIMEOUT_SECONDS
        parsed = parse_wechat(data, filename, deadline, PARSE_TIMEOUT_SECONDS) if source == "WECHAT" else parse_alipay(data, filename, deadline, PARSE_TIMEOUT_SECONDS)
        unmapped = categorize_rows(db, current_user.id, source, parsed.rows)
        existing = _find_existing_external_ids(db, current_user.id, source, {row.external_tx_id for row in parsed.rows})
        for row in parsed.rows:
            row.is_duplicate = row.external_tx_id in existing and not row.id_collision
        batch = ImportBatch(user_id=current_user.id, source=source, filename=filename[:255], status="PREVIEW", total_rows=parsed.total_rows, invalid_rows=parsed.invalid_rows, expires_at=_now() + PREVIEW_TTL)
        db.add(batch)
        db.flush()
        staging_rows = [_row_to_staging(row, batch.id, current_user.id) for row in parsed.rows]
        db.add_all(staging_rows)
        db.flush()
        staging_by_external = {row.external_tx_id: staging for row, staging in zip(parsed.rows, staging_rows) if row.tx_type == "EXPENSE" and not row.id_collision}
        for row, staging in zip(parsed.rows, staging_rows):
            parent = staging_by_external.get(row.parent_external_tx_id or "")
            if parent is not None and row.tx_type == "REFUND" and staging.suggested_refund_of_id is None:
                staging.suggested_refund_of_staging_id = parent.id
        db.commit()
        return _preview_response(batch, staging_rows, _summary(staging_rows, parsed.total_rows, parsed.invalid_rows), unmapped)
    except Exception:
        db.rollback()
        raise
    finally:
        _release_preview_slot(current_user.id)


def abandon_preview(db: Session, current_user: User, batch_id: int) -> None:
    batch = db.scalar(select(ImportBatch).where(ImportBatch.user_id == current_user.id, ImportBatch.id == batch_id).with_for_update())
    if batch is None:
        raise not_found("import_batch", batch_id)
    if batch.status != "PREVIEW":
        code = "BATCH_ALREADY_COMMITTED" if batch.status == "COMMITTED" else "BATCH_ALREADY_ROLLED_BACK"
        raise AppError(409, code, detail={"batch_id": batch.id, "status": batch.status})
    db.delete(batch)
    db.commit()


def _load_batch_for_user(db: Session, user_id: int, batch_id: int) -> ImportBatch:
    batch = db.scalar(select(ImportBatch).where(ImportBatch.user_id == user_id, ImportBatch.id == batch_id).with_for_update())
    if batch is None:
        raise not_found("import_batch", batch_id)
    return batch


def _validation_failure(errors: list[dict[str, Any]]) -> AppError:
    return _error("IMPORT_VALIDATION_FAILED", errors, 422, "导入行服务端校验失败")


def _load_account(db: Session, user_id: int, account_id: int | None, staging_id: int, field: str) -> Account | None:
    if account_id is None:
        return None
    account = db.scalar(select(Account).where(Account.user_id == user_id, Account.id == account_id))
    if account is None:
        raise _validation_failure([{"staging_id": staging_id, "field": field, "code": "NOT_FOUND", "message": "账户不存在或不属于当前用户"}])
    if account.is_archived:
        raise _validation_failure([{"staging_id": staging_id, "field": field, "code": "ARCHIVED", "message": "不能引用已停用账户"}])
    return account


def _load_category(db: Session, user_id: int, category_id: int | None, staging_id: int, tx_type: str) -> Category | None:
    if category_id is None:
        return None
    category = db.scalar(select(Category).where(Category.user_id == user_id, Category.id == category_id))
    if category is None:
        raise _validation_failure([{"staging_id": staging_id, "field": "category_id", "code": "NOT_FOUND", "message": "分类不存在或不属于当前用户"}])
    expected_flow = "EXPENSE" if tx_type in {"EXPENSE", "REFUND"} else "INCOME"
    if category.level != 2 or category.flow_type != expected_flow:
        raise _validation_failure([{"staging_id": staging_id, "field": "category_id", "code": "CATEGORY_FLOW_MISMATCH", "message": "分类方向与流水类型不兼容"}])
    parent = db.scalar(select(Category).where(Category.user_id == user_id, Category.id == category.parent_id))
    if category.is_archived or (parent is not None and parent.is_archived):
        raise _validation_failure([{"staging_id": staging_id, "field": "category_id", "code": "ARCHIVED", "message": "不能引用已停用分类"}])
    return category


def _balance_delta(tx_type: str, amount_cents: int, account_id: int, to_account_id: int | None) -> dict[int, int]:
    if tx_type == "EXPENSE":
        return {account_id: -amount_cents}
    if tx_type in {"INCOME", "REFUND"}:
        return {account_id: amount_cents}
    if to_account_id is None:
        return {account_id: -amount_cents}
    return {account_id: -amount_cents, to_account_id: amount_cents}


def _lock_accounts(db: Session, user_id: int, account_ids: set[int]) -> dict[int, Account]:
    if not account_ids:
        return {}
    rows = db.scalars(select(Account).where(Account.user_id == user_id, Account.id.in_(sorted(account_ids))).order_by(Account.id.asc()).with_for_update().execution_options(populate_existing=True)).all()
    result = {row.id: row for row in rows}
    if len(result) != len(account_ids):
        missing = sorted(account_ids - set(result))
        raise _validation_failure([{"field": "account_id", "code": "NOT_FOUND", "message": f"账户不存在: {missing[0]}"}])
    return result


def _upsert_payment_mapping(db: Session, user_id: int, source: str, raw_pay_method: str, account_id: int) -> None:
    mapping = db.scalar(select(PaymentAccountMapping).where(PaymentAccountMapping.user_id == user_id, PaymentAccountMapping.source == source, PaymentAccountMapping.raw_pay_method == raw_pay_method).with_for_update())
    if mapping is None:
        db.add(PaymentAccountMapping(user_id=user_id, source=source, raw_pay_method=raw_pay_method, account_id=account_id))
    else:
        mapping.account_id = account_id
        mapping.updated_at = _now()


def _upsert_merchant_rule(db: Session, user_id: int, merchant: str, flow_type: str, category_id: int) -> None:
    merchant_norm = normalize_merchant(merchant)
    if not merchant_norm:
        return
    rule = db.scalar(select(MerchantRule).where(MerchantRule.user_id == user_id, MerchantRule.merchant_norm == merchant_norm, MerchantRule.flow_type == flow_type).with_for_update())
    if rule is None:
        db.add(MerchantRule(user_id=user_id, merchant_norm=merchant_norm, flow_type=flow_type, category_id=category_id))
    else:
        rule.category_id = category_id
        rule.updated_at = _now()


def _upsert_transfer_rule(db: Session, user_id: int, source: str, staging: ImportStagingRow, from_account_id: int, to_account_id: int) -> None:
    key = (TransferAccountMapping.user_id == user_id, TransferAccountMapping.source == source, TransferAccountMapping.tx_kind_norm == staging.raw_tx_kind, TransferAccountMapping.raw_pay_method == staging.raw_pay_method, TransferAccountMapping.counterparty_norm == normalize_merchant(staging.merchant))
    rule = db.scalar(select(TransferAccountMapping).where(*key).with_for_update())
    if rule is None:
        db.add(TransferAccountMapping(user_id=user_id, source=source, tx_kind_norm=staging.raw_tx_kind, raw_pay_method=staging.raw_pay_method, counterparty_norm=normalize_merchant(staging.merchant), from_account_id=from_account_id, to_account_id=to_account_id))
    else:
        rule.from_account_id = from_account_id
        rule.to_account_id = to_account_id
        rule.updated_at = _now()


def _insert_transactions(db: Session, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    inserted: list[dict[str, Any]] = []
    chunk_size = 1000
    for offset in range(0, len(rows), chunk_size):
        chunk = rows[offset : offset + chunk_size]
        statement = pg_insert(Transaction).values(chunk).on_conflict_do_nothing().returning(
            Transaction.id,
            Transaction.import_staging_id,
            Transaction.external_tx_id,
        )
        inserted.extend(dict(row) for row in db.execute(statement).mappings().all())
    return inserted


def _build_values(staging: ImportStagingRow, source: str, account_id: int, to_account_id: int | None, category_id: int | None, note: str, refund_of_transaction_id: int | None) -> dict[str, Any]:
    return {
        "user_id": staging.user_id,
        "tx_type": staging.tx_type,
        "amount_cents": staging.amount_cents,
        "account_id": account_id,
        "to_account_id": to_account_id,
        "category_id": category_id,
        "occurred_at": staging.occurred_at,
        "merchant": staging.merchant,
        "note": note,
        "source": source,
        "external_tx_id": staging.external_tx_id,
        "parent_external_tx_id": staging.parent_external_tx_id,
        "refund_of_transaction_id": refund_of_transaction_id,
        "refund_target_type": "EXPENSE" if refund_of_transaction_id is not None else None,
        "import_batch_id": staging.batch_id,
        "import_staging_id": staging.id,
        "import_fingerprint": hash_row(
            staging.tx_type,
            staging.amount_cents,
            account_id,
            to_account_id,
            category_id,
            staging.occurred_at,
            staging.merchant,
            note,
            refund_of_transaction_id,
        ),
    }


def commit_import(db: Session, current_user: User, batch_id: int, data: ImportCommitRequest, idempotency_key: str | None) -> ImportCommitResponse:
    key = _normalize_idempotency_key(idempotency_key)
    request_hash = _request_hash(data.model_dump(mode="json"))
    batch = _load_batch_for_user(db, current_user.id, batch_id)
    cached = _cached_idempotency(db, current_user.id, f"{_COMMIT_SCOPE}:{batch_id}", key, request_hash)
    if cached is not None:
        db.rollback()
        return ImportCommitResponse.model_validate(cached)
    if batch.status == "COMMITTED":
        raise AppError(409, "BATCH_ALREADY_COMMITTED", detail={"batch_id": batch.id, "status": batch.status})
    if batch.status == "ROLLED_BACK":
        raise AppError(409, "BATCH_ALREADY_ROLLED_BACK", detail={"batch_id": batch.id, "status": batch.status})
    if batch.expires_at < _now():
        raise AppError(410, "PREVIEW_EXPIRED", detail={"batch_id": batch.id, "expired_at": batch.expires_at.isoformat()})
    staging_rows = db.scalars(select(ImportStagingRow).where(ImportStagingRow.user_id == current_user.id, ImportStagingRow.batch_id == batch.id).order_by(ImportStagingRow.id.asc()).with_for_update()).all()
    staging_by_id = {row.id: row for row in staging_rows}
    supplied_by_id: dict[int, Any] = {}
    duplicate_request_ids: set[int] = set()
    for item in data.rows:
        if item.staging_id in supplied_by_id:
            duplicate_request_ids.add(item.staging_id)
        supplied_by_id[item.staging_id] = item
    errors: list[dict[str, Any]] = [{"staging_id": value, "field": "staging_id", "code": "DUPLICATE", "message": "同一暂存行重复提交"} for value in sorted(duplicate_request_ids)]
    errors.extend({"staging_id": value, "field": "staging_id", "code": "NOT_FOUND", "message": "暂存行不属于当前批次"} for value in sorted(set(supplied_by_id) - set(staging_by_id)))
    required_ids = {row.id for row in staging_rows if not row.is_duplicate}
    errors.extend({"staging_id": value, "field": "staging_id", "code": "MISSING", "message": "非重复暂存行必须提交"} for value in sorted(required_ids - set(supplied_by_id)))
    if errors:
        raise _validation_failure(errors)
    resolved: dict[int, dict[str, Any]] = {}
    for staging in staging_rows:
        item = supplied_by_id.get(staging.id)
        if item is None or not item.include or staging.is_duplicate:
            continue
        if staging.id_collision:
            errors.append({"staging_id": staging.id, "field": "external_tx_id", "code": "ID_COLLISION", "message": "同文件事件 ID 碰撞需人工确认"})
            continue
        account_id = item.account_id if item.account_id is not None else staging.suggested_account_id
        to_account_id = item.to_account_id if item.to_account_id is not None else staging.suggested_to_account_id
        category_id = item.category_id if staging.tx_type == "TRANSFER" else (
            item.category_id if item.category_id is not None else staging.suggested_category_id
        )
        if staging.tx_type == "TRANSFER":
            if account_id is None:
                errors.append({"staging_id": staging.id, "field": "account_id", "code": "REQUIRED", "message": "转账必须指定转出账户"})
            if to_account_id is None:
                errors.append({"staging_id": staging.id, "field": "to_account_id", "code": "REQUIRED", "message": "转账必须指定转入账户"})
            if account_id is not None and to_account_id is not None and account_id == to_account_id:
                errors.append({"staging_id": staging.id, "field": "to_account_id", "code": "SAME_ACCOUNT", "message": "转账双边账户必须不同"})
            if category_id is not None:
                errors.append({"staging_id": staging.id, "field": "category_id", "code": "FORBIDDEN", "message": "转账不能指定分类"})
        else:
            if account_id is None:
                errors.append({"staging_id": staging.id, "field": "account_id", "code": "REQUIRED", "message": "流水必须指定账户"})
            if category_id is None:
                errors.append({"staging_id": staging.id, "field": "category_id", "code": "REQUIRED", "message": "非转账流水必须指定分类"})
            if to_account_id is not None:
                errors.append({"staging_id": staging.id, "field": "to_account_id", "code": "FORBIDDEN", "message": "非转账流水不能指定转入账户"})
        _load_account(db, current_user.id, account_id, staging.id, "account_id")
        _load_account(db, current_user.id, to_account_id, staging.id, "to_account_id")
        category = _load_category(db, current_user.id, category_id, staging.id, staging.tx_type)
        resolved[staging.id] = {"item": item, "account_id": account_id, "to_account_id": to_account_id, "category_id": category_id, "note": item.note, "category": category}
    if errors:
        raise _validation_failure(errors)
    for mapping in data.pay_method_mappings:
        _load_account(db, current_user.id, mapping.account_id, 0, "account_id")
        if mapping.remember:
            _upsert_payment_mapping(db, current_user.id, batch.source, mapping.raw_pay_method, mapping.account_id)
    for staging_id, values in resolved.items():
        staging = staging_by_id[staging_id]
        item = values["item"]
        if item.remember_merchant and values["category_id"] is not None and staging.tx_type != "TRANSFER":
            _upsert_merchant_rule(db, current_user.id, staging.merchant, "INCOME" if staging.tx_type == "INCOME" else "EXPENSE", values["category_id"])
        if item.remember_transfer and staging.tx_type == "TRANSFER":
            _upsert_transfer_rule(db, current_user.id, batch.source, staging, values["account_id"], values["to_account_id"])
    selected_staging = [staging for staging in staging_rows if staging.id in resolved]
    existing_by_external = _find_existing_external_ids(db, current_user.id, batch.source, {staging.external_tx_id for staging in selected_staging})
    inserted_by_staging: dict[int, int] = {staging.id: existing.id for staging in selected_staging if (existing := existing_by_external.get(staging.external_tx_id)) is not None}
    inserted_values: list[dict[str, Any]] = []
    pass_one = [staging for staging in selected_staging if staging.tx_type != "REFUND" and staging.id not in inserted_by_staging]
    pass_one_values = [_build_values(staging, batch.source, resolved[staging.id]["account_id"], resolved[staging.id]["to_account_id"], resolved[staging.id]["category_id"], resolved[staging.id]["note"], None) for staging in pass_one]
    returned = _insert_transactions(db, pass_one_values)
    returned_by_staging = {row["import_staging_id"]: row["id"] for row in returned}
    inserted_by_staging.update(returned_by_staging)
    inserted_values.extend(values for values in pass_one_values if values["import_staging_id"] in returned_by_staging)
    pass_two_values: list[dict[str, Any]] = []
    for staging in [staging for staging in selected_staging if staging.tx_type == "REFUND" and staging.id not in inserted_by_staging]:
        target_id = staging.suggested_refund_of_id or (inserted_by_staging.get(staging.suggested_refund_of_staging_id) if staging.suggested_refund_of_staging_id is not None else None)
        if target_id is None and staging.parent_external_tx_id:
            parent = db.scalar(select(Transaction).where(Transaction.user_id == current_user.id, Transaction.source == batch.source, Transaction.external_tx_id == staging.parent_external_tx_id, Transaction.tx_type == "EXPENSE"))
            target_id = parent.id if parent is not None else None
        if target_id is not None and db.scalar(select(Transaction.id).where(Transaction.user_id == current_user.id, Transaction.id == target_id, Transaction.tx_type == "EXPENSE")) is None:
            target_id = None
        pass_two_values.append(_build_values(staging, batch.source, resolved[staging.id]["account_id"], None, resolved[staging.id]["category_id"], resolved[staging.id]["note"], target_id))
    returned = _insert_transactions(db, pass_two_values)
    returned_by_staging = {row["import_staging_id"]: row["id"] for row in returned}
    inserted_by_staging.update(returned_by_staging)
    inserted_values.extend(values for values in pass_two_values if values["import_staging_id"] in returned_by_staging)
    deltas: dict[int, int] = defaultdict(int)
    for values in inserted_values:
        for account_id, delta in _balance_delta(values["tx_type"], values["amount_cents"], values["account_id"], values["to_account_id"]).items():
            deltas[account_id] += delta
    accounts = _lock_accounts(db, current_user.id, set(deltas))
    for account_id, delta in deltas.items():
        accounts[account_id].current_balance_cents += delta
    body = {"batch_id": batch.id, "status": "COMMITTED", "imported_rows": len(inserted_values), "skipped_rows": len(staging_rows) - len(inserted_values)}
    batch.status = "COMMITTED"
    batch.imported_rows = body["imported_rows"]
    batch.skipped_rows = body["skipped_rows"]
    batch.committed_at = _now()
    _save_idempotency(db, current_user.id, f"{_COMMIT_SCOPE}:{batch.id}", key, request_hash, body)
    db.commit()
    return ImportCommitResponse.model_validate(body)


def _mutated_ids(db: Session, batch: ImportBatch, rows: list[Transaction]) -> list[int]:
    mutated: set[int] = set()
    current_staging_ids: set[int] = set()
    staging_by_id = {
        staging.id: staging
        for staging in db.scalars(
            select(ImportStagingRow).where(
                ImportStagingRow.user_id == batch.user_id,
                ImportStagingRow.batch_id == batch.id,
            )
        ).all()
    }
    for row in rows:
        if row.import_staging_id is not None:
            current_staging_ids.add(row.import_staging_id)
        fingerprint = hash_row(
            row.tx_type,
            row.amount_cents,
            row.account_id,
            row.to_account_id,
            row.category_id,
            row.occurred_at,
            row.merchant,
            row.note,
            row.refund_of_transaction_id,
        )
        if row.import_fingerprint == fingerprint:
            continue
        legacy_fingerprint = legacy_hash_row(
            row.tx_type,
            row.amount_cents,
            row.account_id,
            row.to_account_id,
            row.category_id,
            row.occurred_at,
        )
        if row.import_fingerprint != legacy_fingerprint:
            mutated.add(row.id)
            continue
        staging = staging_by_id.get(row.import_staging_id)
        if staging is None or row.merchant != staging.merchant or row.note != staging.item_desc:
            mutated.add(row.id)
    if len(rows) != batch.imported_rows:
        expected_staging_ids = set(db.scalars(select(ImportStagingRow.id).where(ImportStagingRow.user_id == batch.user_id, ImportStagingRow.batch_id == batch.id)).all())
        mutated.update(sorted(expected_staging_ids - current_staging_ids))
    return sorted(mutated)


def rollback_import(db: Session, current_user: User, batch_id: int, idempotency_key: str | None) -> ImportRollbackResponse:
    key = _normalize_idempotency_key(idempotency_key)
    request_hash = _request_hash({})
    batch = _load_batch_for_user(db, current_user.id, batch_id)
    cached = _cached_idempotency(db, current_user.id, f"{_ROLLBACK_SCOPE}:{batch_id}", key, request_hash)
    if cached is not None:
        db.rollback()
        return ImportRollbackResponse.model_validate(cached)
    if batch.status == "ROLLED_BACK":
        raise AppError(409, "BATCH_ALREADY_ROLLED_BACK", detail={"batch_id": batch.id, "status": batch.status})
    if batch.status != "COMMITTED":
        raise AppError(409, "BATCH_ALREADY_COMMITTED", detail={"batch_id": batch.id, "status": batch.status})
    rows = db.scalars(select(Transaction).where(Transaction.user_id == current_user.id, Transaction.import_batch_id == batch.id).order_by(Transaction.id.asc()).with_for_update().execution_options(populate_existing=True)).all()
    mutated_ids = _mutated_ids(db, batch, rows)
    if len(rows) != batch.imported_rows or mutated_ids:
        raise AppError(409, "BATCH_MUTATED", detail={"expected_rows": batch.imported_rows, "actual_rows": len(rows), "mutated_transaction_ids": mutated_ids})
    deltas: dict[int, int] = defaultdict(int)
    for row in rows:
        for account_id, delta in _balance_delta(row.tx_type, row.amount_cents, row.account_id, row.to_account_id).items():
            deltas[account_id] += delta
    accounts = _lock_accounts(db, current_user.id, set(deltas))
    for account_id, delta in deltas.items():
        accounts[account_id].current_balance_cents -= delta
    for row in rows:
        db.delete(row)
    db.flush()
    batch.status = "ROLLED_BACK"
    batch.rolled_back_at = _now()
    body = {"batch_id": batch.id, "status": "ROLLED_BACK", "deleted_rows": len(rows)}
    _save_idempotency(db, current_user.id, f"{_ROLLBACK_SCOPE}:{batch.id}", key, request_hash, body)
    db.commit()
    return ImportRollbackResponse.model_validate(body)


def list_import_batches(db: Session, current_user: User) -> ImportBatchListResponse:
    rows = db.scalars(select(ImportBatch).where(ImportBatch.user_id == current_user.id, ImportBatch.status.in_(["COMMITTED", "ROLLED_BACK"])).order_by(ImportBatch.created_at.desc(), ImportBatch.id.desc())).all()
    return ImportBatchListResponse(items=[ImportBatchOut(batch_id=row.id, source=row.source, filename=row.filename, status=row.status, total_rows=row.total_rows, invalid_rows=row.invalid_rows, imported_rows=row.imported_rows, skipped_rows=row.skipped_rows, expires_at=row.expires_at, created_at=row.created_at, committed_at=row.committed_at, rolled_back_at=row.rolled_back_at) for row in rows])
