from __future__ import annotations

from collections import defaultdict
import re
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Account,
    Category,
    KeywordRule,
    MerchantRule,
    PaymentAccountMapping,
    Transaction,
    TransferAccountMapping,
)
from app.parsers.base import ParsedRow, clean_text


def normalize_merchant(value: str) -> str:
    return re.sub(r"\s+", " ", clean_text(value)).strip().lower()


def normalize_mapping_text(value: str) -> str:
    return clean_text(value)


def _flow_type(row: ParsedRow) -> str:
    return "INCOME" if row.tx_type == "INCOME" else "EXPENSE"


def _load_categories(db: Session, user_id: int) -> tuple[dict[tuple[str, str], int], dict[int, Category]]:
    from sqlalchemy.orm import aliased

    parent = aliased(Category)
    categories = list(
        db.scalars(
            select(Category)
            .join(parent, (parent.user_id == user_id) & (parent.id == Category.parent_id))
            .where(
                Category.user_id == user_id,
                Category.level == 2,
                Category.is_archived.is_(False),
                parent.is_archived.is_(False),
            )
        ).all()
    )
    by_name = {(category.flow_type, category.name): category.id for category in categories}
    return by_name, {category.id: category for category in categories}


def _find_platform_category(
    raw_text: str,
    flow_type: str,
    category_by_name: dict[tuple[str, str], int],
    category_by_id: dict[int, Category],
) -> int | None:
    text = clean_text(raw_text).lower()
    if not text:
        return None
    for (category_flow, name), category_id in category_by_name.items():
        if category_flow == flow_type and name.lower() in text and not category_by_id[category_id].is_archived:
            return category_id

    parent_keywords = (
        (("餐饮", "美食", "外卖", "咖啡", "茶饮"), "餐饮美食", "外卖"),
        (("交通", "出行", "打车", "公交", "地铁", "加油", "停车"), "交通出行", "其他交通"),
        (("购物", "消费", "淘宝", "京东", "服饰", "数码"), "购物消费", "其他购物"),
        (("居家", "生活缴费", "水电", "燃气", "话费", "房租"), "居家生活", "家庭用品"),
        (("医疗", "健康", "药品", "医院"), "医疗健康", "医疗"),
        (("娱乐", "休闲", "电影", "旅游", "运动"), "娱乐休闲", "其他娱乐"),
        (("红包", "人情", "送礼", "聚会"), "人情往来", "红包"),
        (("教育", "学习", "培训", "书籍"), "教育学习", "其他支出"),
        (("工资", "奖金", "补贴"), "工资收入", "工资"),
        (("利息", "投资", "收益"), "投资理财", "利息"),
    )
    for needles, parent_name, child_name in parent_keywords:
        if any(needle in text for needle in needles):
            category_id = category_by_name.get((flow_type, child_name))
            if category_id is not None and not category_by_id[category_id].is_archived:
                return category_id
            parent_id = next(
                (
                    category.id
                    for category in category_by_id.values()
                    if category.flow_type == flow_type
                    and category.parent_id is not None
                    and category.name == child_name
                    and not category.is_archived
                ),
                None,
            )
            if parent_id is not None:
                return parent_id
    return None


def _is_personal_qr_without_description(row: ParsedRow) -> bool:
    if row.tx_type == "TRANSFER" or clean_text(row.item_desc):
        return False
    text = " ".join((row.merchant, row.raw_pay_method, row.raw_tx_kind)).lower()
    return any(token in text for token in ("个人", "二维码", "扫码", "qr"))


def _apply_regular_category(
    row: ParsedRow,
    merchant_rules: dict[tuple[str, str], int],
    keyword_rules: list[KeywordRule],
    category_by_name: dict[tuple[str, str], int],
    category_by_id: dict[int, Category],
) -> None:
    if _is_personal_qr_without_description(row):
        row.suggested_category_id = None
        row.match_source = "UNCONFIRMED"
        return
    flow_type = _flow_type(row)
    merchant_norm = normalize_merchant(row.merchant)
    merchant_category = merchant_rules.get((merchant_norm, flow_type))
    if merchant_category is not None:
        category = category_by_id.get(merchant_category)
        if category is not None and not category.is_archived:
            row.suggested_category_id = merchant_category
            row.match_source = "MERCHANT_RULE"
            return
    target = f"{clean_text(row.merchant)} {clean_text(row.item_desc)}".lower()
    candidates = [
        rule
        for rule in keyword_rules
        if rule.flow_type == flow_type and clean_text(rule.pattern).lower() in target
    ]
    candidates.sort(key=lambda rule: (-rule.priority, -len(clean_text(rule.pattern)), rule.id))
    for rule in candidates:
        category = category_by_id.get(rule.category_id)
        if category is not None and not category.is_archived:
            row.suggested_category_id = rule.category_id
            row.match_source = "KEYWORD_RULE"
            return
    platform_category = _find_platform_category(
        row.raw_platform_cat,
        flow_type,
        category_by_name,
        category_by_id,
    )
    if platform_category is not None:
        row.suggested_category_id = platform_category
        row.match_source = "PLATFORM_MAP"
        return
    row.suggested_category_id = None
    row.match_source = "UNCONFIRMED"


def categorize_rows(
    db: Session,
    user_id: int,
    source: str,
    rows: list[ParsedRow],
) -> list[str]:
    category_by_name, category_by_id = _load_categories(db, user_id)
    merchant_rules = {
        (normalize_merchant(rule.merchant_norm), rule.flow_type): rule.category_id
        for rule in db.scalars(select(MerchantRule).where(MerchantRule.user_id == user_id)).all()
    }
    keyword_rules = list(
        db.scalars(select(KeywordRule).where(KeywordRule.user_id == user_id)).all()
    )
    active_account_ids = set(
        db.scalars(
            select(Account.id).where(
                Account.user_id == user_id,
                Account.is_archived.is_(False),
            )
        ).all()
    )
    payment_mappings = {
        normalize_mapping_text(mapping.raw_pay_method): mapping.account_id
        for mapping in db.scalars(
            select(PaymentAccountMapping).where(
                PaymentAccountMapping.user_id == user_id,
                PaymentAccountMapping.source == source,
            )
        ).all()
        if mapping.account_id in active_account_ids
    }
    transfer_mappings = {
        (
            normalize_mapping_text(mapping.tx_kind_norm).lower(),
            normalize_mapping_text(mapping.raw_pay_method),
            normalize_merchant(mapping.counterparty_norm),
        ): mapping
        for mapping in db.scalars(
            select(TransferAccountMapping).where(
                TransferAccountMapping.user_id == user_id,
                TransferAccountMapping.source == source,
            )
        ).all()
        if mapping.from_account_id in active_account_ids and mapping.to_account_id in active_account_ids
    }

    parent_external_ids = {
        row.parent_external_tx_id
        for row in rows
        if row.tx_type == "REFUND" and row.parent_external_tx_id
    }
    existing_parents: dict[str, Transaction] = {}
    if parent_external_ids:
        existing_parents = {
            transaction.external_tx_id: transaction
            for transaction in db.scalars(
                select(Transaction).where(
                    Transaction.user_id == user_id,
                    Transaction.source == source,
                    Transaction.tx_type == "EXPENSE",
                    Transaction.external_tx_id.in_(parent_external_ids),
                )
            ).all()
            if transaction.external_tx_id is not None
        }
    same_batch_parents = {
        row.external_tx_id: row
        for row in rows
        if row.tx_type == "EXPENSE" and not row.id_collision
    }

    unmapped: list[str] = []
    seen_unmapped: set[str] = set()
    for row in rows:
        if row.id_collision:
            row.suggested_category_id = None
            row.match_source = "UNCONFIRMED"
        elif row.tx_type != "REFUND" and row.tx_type != "TRANSFER":
            _apply_regular_category(row, merchant_rules, keyword_rules, category_by_name, category_by_id)
        if row.tx_type == "TRANSFER":
            if not row.id_collision:
                row.suggested_category_id = None
                row.match_source = "TRANSFER"
            key = (
                normalize_mapping_text(row.raw_tx_kind).lower(),
                normalize_mapping_text(row.raw_pay_method),
                normalize_merchant(row.merchant),
            )
            mapping = transfer_mappings.get(key)
            if mapping is not None:
                row.suggested_account_id = mapping.from_account_id
                row.suggested_to_account_id = mapping.to_account_id
                if not row.id_collision:
                    row.match_source = "TRANSFER"
            else:
                row.suggested_account_id = payment_mappings.get(normalize_mapping_text(row.raw_pay_method))
                if row.suggested_account_id is None or row.suggested_to_account_id is None:
                    if row.raw_pay_method and row.raw_pay_method not in seen_unmapped:
                        unmapped.append(row.raw_pay_method)
                        seen_unmapped.add(row.raw_pay_method)
        else:
            row.suggested_account_id = payment_mappings.get(normalize_mapping_text(row.raw_pay_method))
            if row.suggested_account_id is None and row.raw_pay_method and row.raw_pay_method not in seen_unmapped:
                unmapped.append(row.raw_pay_method)
                seen_unmapped.add(row.raw_pay_method)

    for row in rows:
        if row.tx_type != "REFUND" or row.id_collision:
            continue
        existing = existing_parents.get(row.parent_external_tx_id or "")
        if existing is not None:
            row.suggested_refund_of_id = existing.id
            row.suggested_refund_target_type = "EXPENSE"
            if existing.category_id in category_by_id:
                row.suggested_category_id = existing.category_id
                row.match_source = "REFUND_TRACE"
            else:
                row.suggested_category_id = None
                row.match_source = "UNCONFIRMED"
            continue
        same_batch = same_batch_parents.get(row.parent_external_tx_id or "")
        if same_batch is not None:
            row.refund_parent_row = same_batch
            row.suggested_category_id = same_batch.suggested_category_id
            row.match_source = "REFUND_TRACE"
            continue
        _apply_regular_category(row, merchant_rules, keyword_rules, category_by_name, category_by_id)
        row.suggested_account_id = payment_mappings.get(normalize_mapping_text(row.raw_pay_method))
        if row.suggested_account_id is None and row.raw_pay_method and row.raw_pay_method not in seen_unmapped:
            unmapped.append(row.raw_pay_method)
            seen_unmapped.add(row.raw_pay_method)
    return unmapped
