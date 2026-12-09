from __future__ import annotations

from time import monotonic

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


ALIPAY_ALIASES = {
    "occurred_at": ("交易时间", "付款时间"),
    "direction": ("收/支",),
    "amount": ("金额", "金额(元)"),
    "status": ("交易状态",),
    "tx_no": ("交易订单号", "交易号"),
    "merchant": ("交易对方",),
    "raw_pay_method": ("收/付款方式", "支付方式"),
    "raw_tx_kind": ("交易分类",),
    "merchant_order_no": ("商家订单号", "商户订单号"),
    "item_desc": ("商品说明", "商品名称"),
    "note": ("备注",),
}
ALIPAY_REQUIRED = (
    "occurred_at",
    "direction",
    "amount",
    "status",
    "tx_no",
    "merchant",
    "raw_pay_method",
    "raw_tx_kind",
)
_INVALID_STATES = {"交易关闭", "等待付款", "支付失败", "已撤销"}


def _is_refund(direction: str, status: str, item_desc: str) -> bool:
    if direction == "支出":
        return False
    return status == "退款成功" or (direction == "不计收支" and item_desc.startswith("退款-"))


def _classify(direction: str, status: str, item_desc: str) -> str | None:
    if _is_refund(direction, status, item_desc):
        return "REFUND"
    if direction == "不计收支":
        return "TRANSFER"
    if direction == "支出":
        return "EXPENSE"
    if direction == "收入":
        return "INCOME"
    return None


def parse_alipay(data: bytes, filename: str, deadline: float | None, timeout_seconds: float = 15.0) -> ParseResult:
    if not filename.lower().endswith(".csv"):
        raise AppError(422, "VALIDATION_ERROR", message="支付宝账单仅支持 CSV")
    table = scan_table(data, filename, deadline, timeout_seconds)
    header_offset, columns = locate_header(table, ALIPAY_ALIASES, ALIPAY_REQUIRED)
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
        first_value = clean_text(raw_row[0] if raw_row else "")
        if first_value.startswith("---"):
            break
        total_rows += 1
        if total_rows > MAX_ROWS:
            raise AppError(
                422,
                "TOO_MANY_ROWS",
                message="账单行数超过上限",
                detail={"max_rows": MAX_ROWS},
            )
        status = clean_text(value_at(raw_row, columns, "status"))
        if status in _INVALID_STATES:
            invalid_rows += 1
            continue
        item_desc = clean_text(value_at(raw_row, columns, "item_desc"))
        amount_cents = parse_amount_cents(value_at(raw_row, columns, "amount"), physical_index)
        if amount_cents == 0:
            invalid_rows += 1
            continue
        direction = clean_text(value_at(raw_row, columns, "direction"))
        tx_type = _classify(direction, status, item_desc)
        if tx_type is None:
            invalid_rows += 1
            continue
        occurred_at = parse_datetime(
            value_at(raw_row, columns, "occurred_at"),
            physical_index,
            table.excel_epoch,
        )
        merchant = clean_text(value_at(raw_row, columns, "merchant"))
        raw_pay_method = clean_text(value_at(raw_row, columns, "raw_pay_method"))
        raw_tx_kind = clean_text(value_at(raw_row, columns, "raw_tx_kind"))
        merchant_order_no = clean_text(value_at(raw_row, columns, "merchant_order_no")) or None
        external_tx_id, parent_external_tx_id, is_hash_id = make_external_ids(
            source="ALIPAY",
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
