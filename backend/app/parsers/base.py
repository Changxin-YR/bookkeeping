from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
import csv
import hashlib
import io
import re
from pathlib import Path
from time import monotonic
from typing import Any, Iterable, Iterator
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

from app.errors import AppError
from app.schemas.common import MAX_AMOUNT_CENTS


UTC8 = ZoneInfo("Asia/Shanghai")
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_ROWS = 10_000
MAX_CELLS = 300_000
MAX_HEADER_SCAN_ROWS = 50


@dataclass
class ParsedRow:
    row_index: int
    tx_type: str
    amount_cents: int
    occurred_at: datetime
    merchant: str
    item_desc: str
    raw_tx_kind: str
    raw_pay_method: str
    raw_platform_cat: str
    external_tx_id: str
    parent_external_tx_id: str | None
    merchant_order_no: str | None = None
    is_hash_id: bool = False
    id_collision: bool = False
    suggested_account_id: int | None = None
    suggested_to_account_id: int | None = None
    suggested_category_id: int | None = None
    suggested_refund_of_id: int | None = None
    suggested_refund_of_staging_id: int | None = None
    suggested_refund_target_type: str | None = None
    refund_parent_row: ParsedRow | None = None
    match_source: str = "UNCONFIRMED"
    is_duplicate: bool = False


@dataclass(frozen=True)
class ParseResult:
    rows: list[ParsedRow]
    total_rows: int
    invalid_rows: int


@dataclass(frozen=True)
class TableData:
    rows: list[tuple[int, list[Any]]]
    excel_epoch: datetime


class _Deadline:
    def __init__(self, deadline: float | None, timeout_seconds: float):
        self.deadline = deadline
        self.timeout_seconds = timeout_seconds

    def check(self) -> None:
        if self.deadline is not None and monotonic() > self.deadline:
            raise AppError(
                408,
                "PARSE_TIMEOUT",
                message="账单解析超过时间限制",
                detail={"timeout_seconds": self.timeout_seconds},
            )


def check_deadline(deadline: float | None, timeout_seconds: float = 15.0) -> None:
    _Deadline(deadline, timeout_seconds).check()


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (datetime, date, time)):
        return str(value)
    text = str(value)
    text = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", text)
    text = text.replace("\t", "").replace("\u3000", " ").replace("\xa0", " ")
    return " ".join(text.strip().split())


def clean_id(value: Any) -> str | None:
    text = clean_text(value)
    if not text or all(char in "/-—_" for char in text):
        return None
    return text


def _amount_error(row_index: int, raw_value: Any) -> AppError:
    return AppError(
        400,
        "INVALID_AMOUNT_PRECISION",
        message="账单金额无法解析或超过两位小数",
        detail={"row_index": row_index, "raw_value": clean_text(raw_value)},
    )


def parse_amount_cents(raw_value: Any, row_index: int) -> int:
    if isinstance(raw_value, bool):
        raise _amount_error(row_index, raw_value)
    text = clean_text(raw_value)
    text = text.replace("¥", "").replace("￥", "").replace(",", "").replace(" ", "")
    if not text:
        raise _amount_error(row_index, raw_value)
    try:
        value = Decimal(text)
    except (InvalidOperation, ValueError):
        raise _amount_error(row_index, raw_value) from None
    if not value.is_finite() or value < 0:
        raise _amount_error(row_index, raw_value)
    scaled = value * 100
    if scaled != scaled.to_integral_value():
        raise _amount_error(row_index, raw_value)
    amount = int(scaled)
    if amount > MAX_AMOUNT_CENTS:
        raise AppError(
            422,
            "AMOUNT_TOO_LARGE",
            detail={"row_index": row_index, "max_cents": MAX_AMOUNT_CENTS},
        )
    return amount


def _localize(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC8)
    return value.astimezone(UTC8)


def parse_datetime(value: Any, row_index: int, excel_epoch: datetime | None = None) -> datetime:
    if isinstance(value, datetime):
        return _localize(value)
    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=UTC8)
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        epoch = excel_epoch or datetime(1899, 12, 30, tzinfo=UTC8)
        try:
            number = float(value)
            if number < 0:
                raise ValueError
            return epoch + timedelta(days=number)
        except (OverflowError, ValueError):
            raise AppError(
                422,
                "VALIDATION_ERROR",
                detail=[{"field": "occurred_at", "row_index": row_index, "message": "交易时间无效"}],
            ) from None
    text = clean_text(value)
    if not text:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            detail=[{"field": "occurred_at", "row_index": row_index, "message": "交易时间不能为空"}],
        )
    normalized = text.replace("/", "-").replace("T", " ")
    parsed: datetime | None = None
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        for pattern in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d",
        ):
            try:
                parsed = datetime.strptime(normalized, pattern)
                break
            except ValueError:
                continue
    if parsed is None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            detail=[{"field": "occurred_at", "row_index": row_index, "message": "交易时间无效"}],
        )
    return _localize(parsed)


def _csv_rows(data: bytes, deadline: float | None, timeout_seconds: float) -> list[tuple[int, list[Any]]]:
    decoder_error: UnicodeDecodeError | None = None
    decoded: str | None = None
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            decoded = data.decode(encoding)
            break
        except UnicodeDecodeError as exc:
            decoder_error = exc
    if decoded is None:
        raise AppError(400, "UNSUPPORTED_ENCODING", message="账单编码不支持") from decoder_error

    result: list[tuple[int, list[Any]]] = []
    cells = 0
    reader = csv.reader(io.StringIO(decoded))
    for row_index, row in enumerate(reader, start=1):
        check_deadline(deadline, timeout_seconds)
        cells += len(row)
        if cells > MAX_CELLS:
            raise AppError(
                422,
                "TOO_MANY_CELLS",
                message="账单单元格数量超过上限",
                detail={"max_cells": MAX_CELLS},
            )
        result.append((row_index, row))
    return result


def _xml_namespace(tag: str) -> str:
    if tag.startswith("{"):
        return tag.split("}", 1)[0] + "}"
    return ""


def _xlsx_text(element: ElementTree.Element | None) -> str:
    if element is None:
        return ""
    return "".join(element.itertext())


def _xlsx_rows(data: bytes, deadline: float | None, timeout_seconds: float) -> TableData:
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            workbook_xml = ElementTree.fromstring(archive.read("xl/workbook.xml"))
            workbook_ns = _xml_namespace(workbook_xml.tag)
            workbook_pr = workbook_xml.find(f"{workbook_ns}workbookPr")
            date1904 = workbook_pr is not None and workbook_pr.attrib.get("date1904") in {"1", "true", "True"}
            epoch = datetime(1904, 1, 1, tzinfo=UTC8) if date1904 else datetime(1899, 12, 30, tzinfo=UTC8)
            shared_strings: list[str] = []
            if "xl/sharedStrings.xml" in archive.namelist():
                shared_xml = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
                shared_ns = _xml_namespace(shared_xml.tag)
                shared_strings = [_xlsx_text(si) for si in shared_xml.findall(f"{shared_ns}si")]
            sheet_name = "xl/worksheets/sheet1.xml"
            if sheet_name not in archive.namelist():
                workbook_rels = "xl/_rels/workbook.xml.rels"
                rel_xml = ElementTree.fromstring(archive.read(workbook_rels))
                rel_ns = _xml_namespace(rel_xml.tag)
                relationships = {
                    rel.attrib.get("Id"): rel.attrib.get("Target", "")
                    for rel in rel_xml.findall(f"{rel_ns}Relationship")
                }
                sheet = workbook_xml.find(f"{workbook_ns}sheets/{workbook_ns}sheet")
                rel_id = sheet.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id") if sheet is not None else None
                target = relationships.get(rel_id, "worksheets/sheet1.xml")
                sheet_name = "xl/" + target.lstrip("/")
            sheet_xml = ElementTree.fromstring(archive.read(sheet_name))
    except (BadZipFile, KeyError, ElementTree.ParseError) as exc:
        raise AppError(422, "VALIDATION_ERROR", message="XLSX 文件无法解析") from exc

    sheet_ns = _xml_namespace(sheet_xml.tag)
    rows: list[tuple[int, list[Any]]] = []
    cells = 0
    for row_element in sheet_xml.findall(f".//{sheet_ns}row"):
        check_deadline(deadline, timeout_seconds)
        row_index = int(row_element.attrib.get("r", len(rows) + 1))
        values: dict[int, Any] = {}
        max_column = -1
        for cell in row_element.findall(f"{sheet_ns}c"):
            check_deadline(deadline, timeout_seconds)
            cells += 1
            if cells > MAX_CELLS:
                raise AppError(
                    422,
                    "TOO_MANY_CELLS",
                    message="账单单元格数量超过上限",
                    detail={"max_cells": MAX_CELLS},
                )
            reference = cell.attrib.get("r", "A1")
            letters = re.match(r"[A-Za-z]+", reference)
            column = 0
            if letters:
                for char in letters.group(0).upper():
                    column = column * 26 + ord(char) - ord("A") + 1
                column -= 1
            max_column = max(max_column, column)
            cell_type = cell.attrib.get("t")
            value_element = cell.find(f"{sheet_ns}v")
            if cell_type == "inlineStr":
                value: Any = _xlsx_text(cell.find(f"{sheet_ns}is"))
            elif cell_type == "s":
                raw = _xlsx_text(value_element)
                try:
                    value = shared_strings[int(raw)]
                except (ValueError, IndexError):
                    value = raw
            elif cell_type == "b":
                value = _xlsx_text(value_element) == "1"
            else:
                raw = _xlsx_text(value_element)
                if raw == "":
                    value = ""
                else:
                    try:
                        numeric = float(raw)
                        value = int(numeric) if numeric.is_integer() else numeric
                    except ValueError:
                        value = raw
            values[column] = value
        rows.append((row_index, [values.get(index, "") for index in range(max_column + 1)]))
    return TableData(rows=rows, excel_epoch=epoch)


def scan_table(data: bytes, filename: str, deadline: float | None, timeout_seconds: float) -> TableData:
    if len(data) > MAX_FILE_BYTES:
        raise AppError(
            413,
            "FILE_TOO_LARGE",
            message="账单文件超过 10 MB 限制",
            detail={"max_bytes": MAX_FILE_BYTES},
        )
    suffix = Path(filename).suffix.lower()
    if suffix == ".xlsx":
        table = _xlsx_rows(data, deadline, timeout_seconds)
    elif suffix == ".csv":
        table = TableData(rows=_csv_rows(data, deadline, timeout_seconds), excel_epoch=datetime(1899, 12, 30, tzinfo=UTC8))
    else:
        raise AppError(422, "VALIDATION_ERROR", message="账单文件格式不支持")
    if len(table.rows) > MAX_ROWS + MAX_HEADER_SCAN_ROWS + 1:
        raise AppError(
            422,
            "TOO_MANY_ROWS",
            message="账单行数超过上限",
            detail={"max_rows": MAX_ROWS},
        )
    return table


def _header_key(value: Any) -> str:
    return clean_text(value).replace(" ", "")


def locate_header(
    table: TableData,
    aliases: dict[str, tuple[str, ...]],
    required_fields: tuple[str, ...],
) -> tuple[int, dict[str, int]]:
    normalized_aliases = {
        field: {_header_key(alias) for alias in field_aliases}
        for field, field_aliases in aliases.items()
    }
    for offset, (_, row) in enumerate(table.rows[:MAX_HEADER_SCAN_ROWS]):
        found: dict[str, int] = {}
        for index, value in enumerate(row):
            key = _header_key(value)
            if not key:
                continue
            for field, field_aliases in normalized_aliases.items():
                if field not in found and key in field_aliases:
                    found[field] = index
        if all(field in found for field in required_fields):
            return offset, found
    missing = [aliases[field][0] for field in required_fields if not any(_header_key(alias) in {_header_key(value) for _, row in table.rows[:MAX_HEADER_SCAN_ROWS] for value in row} for alias in aliases[field])]
    raise AppError(
        400,
        "MISSING_REQUIRED_COLUMNS",
        message="账单缺少必需列或未找到表头",
        detail={"missing_columns": missing or list(required_fields)},
    )


def value_at(row: list[Any], columns: dict[str, int], field: str) -> Any:
    index = columns.get(field)
    if index is None or index >= len(row):
        return ""
    return row[index]


def row_has_content(row: Iterable[Any]) -> bool:
    return any(clean_text(value) for value in row)


MAX_EXTERNAL_ID_LENGTH = 160


def fit_external_id(value: str) -> str:
    """Keep event ids inside the DB column without losing uniqueness.

    Historical imports stored shortened ids, but shortening is lossy: two ids
    sharing the first 160 chars collide.  A digest of the full value keeps the
    id deterministic across re-uploads and stable across row reordering.
    """
    if len(value) <= MAX_EXTERNAL_ID_LENGTH:
        return value
    return f"HASH:{hashlib.sha256(value.encode('utf-8')).hexdigest()}"


def make_external_ids(
    *,
    source: str,
    tx_type: str,
    tx_no: Any,
    merchant_order_no: Any,
    occurred_at: datetime,
    amount_cents: int,
    merchant: str,
    item_desc: str,
    raw_pay_method: str,
) -> tuple[str, str | None, bool]:
    clean_tx_no = clean_id(tx_no)
    clean_merchant_order_no = clean_id(merchant_order_no)
    if tx_type == "REFUND":
        parent_external = f"PAY:{clean_tx_no}" if clean_tx_no else None
        if clean_tx_no and clean_merchant_order_no and clean_merchant_order_no != clean_tx_no:
            external = f"REFUND:{clean_tx_no}:{clean_merchant_order_no}:{amount_cents}"
        elif clean_tx_no:
            external = f"REFUND:{clean_tx_no}:{int(occurred_at.timestamp())}:{amount_cents}"
        else:
            payload = "|".join(
                (
                    source,
                    occurred_at.isoformat(),
                    tx_type,
                    str(amount_cents),
                    merchant,
                    item_desc,
                    raw_pay_method,
                )
            )
            external = f"HASH:{hashlib.sha256(payload.encode('utf-8')).hexdigest()}"
        fitted_external = fit_external_id(external)
        return (
            fitted_external,
            fit_external_id(parent_external) if parent_external else None,
            not bool(clean_tx_no) or fitted_external.startswith("HASH:"),
        )
    if clean_tx_no:
        prefix = "TRANSFER" if tx_type == "TRANSFER" else "PAY"
        external = fit_external_id(f"{prefix}:{clean_tx_no}")
        return external, None, external.startswith("HASH:")
    payload = "|".join(
        (
            source,
            occurred_at.isoformat(),
            tx_type,
            str(amount_cents),
            merchant,
            item_desc,
            raw_pay_method,
        )
    )
    return fit_external_id(f"HASH:{hashlib.sha256(payload.encode('utf-8')).hexdigest()}"), None, True


def mark_collisions(rows: list[ParsedRow]) -> None:
    groups: dict[str, list[ParsedRow]] = {}
    for row in rows:
        groups.setdefault(row.external_tx_id, []).append(row)
    for group in groups.values():
        if len(group) <= 1:
            continue
        # Two equal-amount refunds of the same order with a shared merchant
        # order number are distinct events when their timestamps differ.
        # Disambiguate them with the timestamp instead of making both
        # unimportable.  Real duplicate rows (same instant) stay collisions.
        if (
            all(row.tx_type == "REFUND" for row in group)
            and len({row.occurred_at for row in group}) == len(group)
        ):
            new_ids = [
                fit_external_id(f"{row.external_tx_id}:{int(row.occurred_at.timestamp())}")
                for row in group
            ]
            if len(set(new_ids)) == len(new_ids):
                for row, new_id in zip(group, new_ids):
                    row.external_tx_id = new_id
                continue
        for row in group:
            row.id_collision = True
            row.match_source = "UNCONFIRMED"


def legacy_hash_row(
    tx_type: str,
    amount_cents: int,
    account_id: int,
    to_account_id: int | None,
    category_id: int | None,
    occurred_at: datetime,
) -> str:
    """Fingerprint used before R3-02 (kept so upgraded batches stay reversible)."""
    payload = "|".join(
        (
            tx_type,
            str(amount_cents),
            str(account_id),
            str(to_account_id or ""),
            str(category_id or ""),
            str(int(occurred_at.timestamp())),
        )
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def hash_row(
    tx_type: str,
    amount_cents: int,
    account_id: int,
    to_account_id: int | None,
    category_id: int | None,
    occurred_at: datetime,
    merchant: str = "",
    note: str = "",
    refund_of_transaction_id: int | None = None,
) -> str:
    payload = "|".join(
        (
            tx_type,
            str(amount_cents),
            str(account_id),
            str(to_account_id or ""),
            str(category_id or ""),
            str(int(occurred_at.timestamp())),
            merchant,
            note,
            str(refund_of_transaction_id or ""),
        )
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
