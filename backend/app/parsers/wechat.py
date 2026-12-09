from __future__ import annotations

from time import monotonic
from typing import Any

from app.errors import AppError
from app.parsers.base import (
    MAX_ROWS,
    ParseResult,
    ParsedRow,
    clean_text,
    locate_header,
    make_external_ids,
    mark_collisions,
    parse_amount_cents,
    parse_datetime,
    row_has_content,
    scan_table,
    value_at,
)


WECHAT_ALIASES = {
    "occurred_at": ("交易时间",),
    "direction": ("收/支",),
    "amount": ("金额(元)", "金额"),
    "status": ("当前状态",),
    "tx_no": ("交易单号",),
    "merchant": ("交易对方",),
    "raw_pay_method": ("支付方式",),
    "raw_tx_kind": ("交易类型",),
    "merchant_order_no": ("商户单号",),
    "item_desc": ("商品", "商品说明"),
    "note": ("备注",),
}
WECHAT_REQUIRED = (
    "occurred_at",
    "direction",
    "amount",
    "status",
    "tx_no",
    "merchant",
    "raw_pay_method",
    "raw_tx_kind",
)

_INVALID_STATES = {"交易关闭", "支付失败", "等待付款", "已撤销"}
_TRANSFER_KINDS = (
    "零钱提现",
    "零钱充值",
    "转入零钱通",
    "零钱通转出",
    "信用卡还款",
    "花呗还款",
    "亲属卡还款",
    "提现",
    "充值",
)


def _invalid_row(value: str) -> bool:
    return value in _INVALID_STATES


def _classify(direction: str, raw_tx_kind: str) -> str | None:
    if direction in {"收入", "/"} and "退款" in raw_tx_kind:
        return "REFUND"
    if direction in {"/", "中性交易"} or any(kind in raw_tx_kind for kind in _TRANSFER_KINDS):
        return "TRANSFER"
    if direction == "支出":
        return "EXPENSE"
    if direction == "收入":
        return "INCOME"
    return None


def parse_wechat(data: bytes, filename: str, deadline: float | None, timeout_seconds: float = 15.0) -> ParseResult:
    if not filename.lower().endswith((".xlsx", ".csv")):
        raise AppError(422, "VALIDATION_ERROR", message="微信账单仅支持 XLSX 或 CSV")
    table = scan_table(data, filename, deadline, timeout_seconds)
    header_offset, columns = locate_header(table, WECHAT_ALIASES, WECHAT_REQUIRED)
    rows: list[ParsedRow] = []
    total_rows = 0
    invalid_rows = 0
    for physical_index, raw_row in table.rows[header_offset + 1 :]:
        if deadline is not None and monotonic() > deadline:
            raise AppError(
                408,
                "PARSE_TIMEOUT",
                message="账单解析超过时间限制",
                detail={"timeout_seconds": timeout_seconds},
            )
        if not row_has_content(raw_row):
            continue
        total_rows += 1
        if total_rows > MAX_ROWS:
            raise AppError(
                422,
                "TOO_MANY_ROWS",
                message="账单行数超过上限",
                detail={"max_rows": MAX_ROWS},
            )
        status = clean_text(value_at(raw_row, columns, "status"))
        if _invalid_row(status):
            invalid_rows += 1
            continue
        amount_cents = parse_amount_cents(value_at(raw_row, columns, "amount"), physical_index)
        if amount_cents == 0:
            invalid_rows += 1
            continue
        direction = clean_text(value_at(raw_row, columns, "direction"))
        raw_tx_kind = clean_text(value_at(raw_row, columns, "raw_tx_kind"))
        tx_type = _classify(direction, raw_tx_kind)
        if tx_type is None:
            invalid_rows += 1
            continue
        occurred_at = parse_datetime(
            value_at(raw_row, columns, "occurred_at"),
            physical_index,
            table.excel_epoch,
        )
        merchant = clean_text(value_at(raw_row, columns, "merchant"))
        item_desc = clean_text(value_at(raw_row, columns, "item_desc"))
        raw_pay_method = clean_text(value_at(raw_row, columns, "raw_pay_method"))
        merchant_order_no = clean_text(value_at(raw_row, columns, "merchant_order_no")) or None
        external_tx_id, parent_external_tx_id, is_hash_id = make_external_ids(
            source="WECHAT",
            tx_type=tx_type,
            tx_no=value_at(raw_row, columns, "tx_no"),
            merchant_order_no=merchant_order_no,
            occurred_at=occurred_at,
            amount_cents=amount_cents,
            merchant=merchant,
            item_desc=item_desc,
            raw_pay_method=raw_pay_method,
        )
        rows.append(
            ParsedRow(
                row_index=physical_index,
                tx_type=tx_type,
                amount_cents=amount_cents,
                occurred_at=occurred_at,
                merchant=merchant,
                item_desc=item_desc,
                raw_tx_kind=raw_tx_kind,
                raw_pay_method=raw_pay_method,
                raw_platform_cat=raw_tx_kind,
                external_tx_id=external_tx_id,
                parent_external_tx_id=parent_external_tx_id,
                merchant_order_no=merchant_order_no,
                is_hash_id=is_hash_id,
            )
        )
    mark_collisions(rows)
    return ParseResult(rows=rows, total_rows=total_rows, invalid_rows=invalid_rows)
