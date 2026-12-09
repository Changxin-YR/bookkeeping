from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BIGINT,
    BigInteger,
    Boolean,
    CHAR,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    func,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
    desc,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={"uq": "%(table_name)s_%(column_0_N_name)s_key"}
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        Index("idx_auth_sessions_user", "user_id"),
        Index("idx_auth_sessions_expires", "expires_at"),
    )

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        UniqueConstraint("user_id", "name"),
        Index("idx_accounts_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    account_type: Mapped[str] = mapped_column(String(24), nullable=False)
    initial_balance_cents: Mapped[int] = mapped_column("initial_balance", BigInteger, nullable=False, default=0)
    current_balance_cents: Mapped[int] = mapped_column("current_balance", BigInteger, nullable=False, default=0)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint("level IN (1, 2)", name="ck_categories_level"),
        CheckConstraint("flow_type IN ('EXPENSE', 'INCOME')", name="ck_categories_flow_type"),
        CheckConstraint("(level = 1 AND parent_id IS NULL) OR (level = 2 AND parent_id IS NOT NULL)", name="ck_categories_parent_level"),
        UniqueConstraint("user_id", "id"),
        UniqueConstraint("user_id", "id", "flow_type", "level"),
        UniqueConstraint("user_id", "flow_type", "parent_id", "name"),
        ForeignKeyConstraint(
            ["user_id", "parent_id", "flow_type", "parent_level"],
            ["categories.user_id", "categories.id", "categories.flow_type", "categories.level"],
            ondelete="RESTRICT",
            name="fk_categories_parent",
        ),
        Index("idx_categories_user_parent", "user_id", "parent_id"),
        Index("uq_categories_l1", "user_id", "flow_type", "name", unique=True, postgresql_where=text("parent_id IS NULL")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    parent_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    flow_type: Mapped[str] = mapped_column(String(16), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    parent_level: Mapped[int | None] = mapped_column(
        SmallInteger,
        Computed("CASE WHEN parent_id IS NOT NULL THEN 1 ELSE NULL END", persisted=True),
    )


class ImportBatch(Base):
    __tablename__ = "import_batches"
    __table_args__ = (
        CheckConstraint("source IN ('WECHAT', 'ALIPAY')", name="ck_import_batches_source"),
        CheckConstraint("status IN ('PREVIEW', 'COMMITTED', 'ROLLED_BACK')", name="ck_import_batches_status"),
        UniqueConstraint("user_id", "id"),
        Index("idx_import_batches_user", "user_id", desc("created_at")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    imported_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW() + INTERVAL '24 hours'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("tx_type IN ('EXPENSE', 'INCOME', 'REFUND', 'TRANSFER')", name="ck_transactions_tx_type"),
        CheckConstraint("amount_cents > 0", name="ck_transactions_amount_positive"),
        CheckConstraint(
            "(tx_type = 'TRANSFER' AND to_account_id IS NOT NULL AND to_account_id <> account_id AND category_id IS NULL) OR (tx_type IN ('EXPENSE', 'INCOME', 'REFUND') AND to_account_id IS NULL AND category_id IS NOT NULL)",
            name="ck_transactions_shape",
        ),
        CheckConstraint("parent_external_tx_id IS NULL OR tx_type = 'REFUND'", name="ck_transactions_parent_external_refund"),
        CheckConstraint(
            "(refund_of_transaction_id IS NULL AND refund_target_type IS NULL) OR (refund_of_transaction_id IS NOT NULL AND refund_target_type = 'EXPENSE' AND tx_type = 'REFUND' AND refund_of_transaction_id <> id)",
            name="ck_transactions_refund_target",
        ),
        UniqueConstraint("user_id", "id"),
        UniqueConstraint("user_id", "id", "tx_type"),
        ForeignKeyConstraint(
            ["user_id", "account_id"],
            ["accounts.user_id", "accounts.id"],
            ondelete="RESTRICT",
            name="fk_transactions_account",
        ),
        ForeignKeyConstraint(
            ["user_id", "to_account_id"],
            ["accounts.user_id", "accounts.id"],
            ondelete="RESTRICT",
            name="fk_transactions_to_account",
        ),
        ForeignKeyConstraint(
            ["user_id", "category_id", "tx_category_flow", "tx_category_level"],
            ["categories.user_id", "categories.id", "categories.flow_type", "categories.level"],
            ondelete="RESTRICT",
            name="fk_transactions_category",
        ),
        ForeignKeyConstraint(
            ["user_id", "import_batch_id"],
            ["import_batches.user_id", "import_batches.id"],
            ondelete="RESTRICT",
            name="fk_transactions_import_batch",
        ),
        ForeignKeyConstraint(
            ["user_id", "import_batch_id", "import_staging_id"],
            ["import_staging_rows.user_id", "import_staging_rows.batch_id", "import_staging_rows.id"],
            ondelete="SET NULL (import_staging_id)",
            name="fk_transactions_import_staging",
        ),
        ForeignKeyConstraint(
            ["user_id", "refund_of_transaction_id", "refund_target_type"],
            ["transactions.user_id", "transactions.id", "transactions.tx_type"],
            ondelete="SET NULL (refund_of_transaction_id, refund_target_type)",
            name="fk_transactions_refund_target",
        ),
        Index("uq_transactions_external", "user_id", "source", "external_tx_id", unique=True, postgresql_where=text("external_tx_id IS NOT NULL")),
        Index("idx_transactions_user_time", "user_id", desc("occurred_at")),
        Index("idx_transactions_user_cat_time", "user_id", "category_id", "occurred_at"),
        Index("idx_transactions_user_parent_ext", "user_id", "source", "external_tx_id"),
        Index("idx_transactions_batch", "user_id", "import_batch_id", postgresql_where=text("import_batch_id IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    tx_type: Mapped[str] = mapped_column(String(16), nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    account_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    to_account_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    category_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    merchant: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    note: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="MANUAL")
    external_tx_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    parent_external_tx_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    refund_of_transaction_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    refund_target_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    import_batch_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    import_staging_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    import_fingerprint: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    tx_category_flow: Mapped[str | None] = mapped_column(
        String(16),
        Computed("CASE WHEN tx_type IN ('EXPENSE', 'REFUND') THEN 'EXPENSE' WHEN tx_type = 'INCOME' THEN 'INCOME' ELSE NULL END", persisted=True),
    )
    tx_category_level: Mapped[int | None] = mapped_column(
        SmallInteger,
        Computed("CASE WHEN category_id IS NOT NULL THEN 2 ELSE NULL END", persisted=True),
    )
class ImportStagingRow(Base):
    __tablename__ = "import_staging_rows"
    __table_args__ = (
        CheckConstraint("tx_type IN ('EXPENSE', 'INCOME', 'REFUND', 'TRANSFER')", name="ck_staging_tx_type"),
        CheckConstraint("amount_cents > 0", name="ck_staging_amount_positive"),
        CheckConstraint("match_source IN ('MERCHANT_RULE', 'KEYWORD_RULE', 'PLATFORM_MAP', 'REFUND_TRACE', 'UNCONFIRMED', 'TRANSFER')", name="ck_staging_match_source"),
        CheckConstraint(
            "(suggested_refund_of_id IS NULL AND suggested_refund_target_type IS NULL) OR (suggested_refund_of_id IS NOT NULL AND suggested_refund_target_type = 'EXPENSE' AND tx_type = 'REFUND')",
            name="ck_staging_refund_target",
        ),
        CheckConstraint("suggested_refund_of_staging_id IS NULL OR (tx_type = 'REFUND' AND suggested_refund_of_staging_id <> id)", name="ck_staging_refund_staging_target"),
        CheckConstraint("NOT (suggested_refund_of_id IS NOT NULL AND suggested_refund_of_staging_id IS NOT NULL)", name="ck_staging_single_refund_target"),
        UniqueConstraint("user_id", "batch_id", "id"),
        ForeignKeyConstraint(
            ["user_id", "batch_id"],
            ["import_batches.user_id", "import_batches.id"],
            ondelete="CASCADE",
            name="fk_staging_batch",
        ),
        ForeignKeyConstraint(
            ["user_id", "suggested_account_id"],
            ["accounts.user_id", "accounts.id"],
            ondelete="SET NULL (suggested_account_id)",
            name="fk_staging_account",
        ),
        ForeignKeyConstraint(
            ["user_id", "suggested_to_account_id"],
            ["accounts.user_id", "accounts.id"],
            ondelete="SET NULL (suggested_to_account_id)",
            name="fk_staging_to_account",
        ),
        ForeignKeyConstraint(
            ["user_id", "suggested_category_id"],
            ["categories.user_id", "categories.id"],
            ondelete="SET NULL (suggested_category_id)",
            name="fk_staging_category",
        ),
        ForeignKeyConstraint(
            ["user_id", "suggested_refund_of_id", "suggested_refund_target_type"],
            ["transactions.user_id", "transactions.id", "transactions.tx_type"],
            ondelete="SET NULL (suggested_refund_of_id, suggested_refund_target_type)",
            name="fk_staging_refund_transaction",
        ),
        ForeignKeyConstraint(
            ["user_id", "batch_id", "suggested_refund_of_staging_id"],
            ["import_staging_rows.user_id", "import_staging_rows.batch_id", "import_staging_rows.id"],
            ondelete="SET NULL (suggested_refund_of_staging_id)",
            name="fk_staging_refund_staging",
        ),
        Index("idx_staging_batch", "user_id", "batch_id", "row_index"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    batch_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    row_index: Mapped[int] = mapped_column(Integer, nullable=False)
    tx_type: Mapped[str] = mapped_column(String(16), nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    merchant: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    item_desc: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    raw_tx_kind: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    raw_pay_method: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    raw_platform_cat: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    external_tx_id: Mapped[str] = mapped_column(String(160), nullable=False)
    parent_external_tx_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    is_hash_id: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    id_collision: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    suggested_account_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    suggested_to_account_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    suggested_category_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    suggested_refund_of_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    suggested_refund_target_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    suggested_refund_of_staging_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    match_source: Mapped[str] = mapped_column(String(24), nullable=False)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
class MerchantRule(Base):
    __tablename__ = "merchant_rules"
    __table_args__ = (
        CheckConstraint("flow_type IN ('EXPENSE', 'INCOME')", name="ck_merchant_rules_flow_type"),
        UniqueConstraint("user_id", "merchant_norm", "flow_type"),
        ForeignKeyConstraint(
            ["user_id", "category_id", "flow_type", "category_level"],
            ["categories.user_id", "categories.id", "categories.flow_type", "categories.level"],
            ondelete="CASCADE",
            name="fk_merchant_rules_category",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    merchant_norm: Mapped[str] = mapped_column(String(128), nullable=False)
    flow_type: Mapped[str] = mapped_column(String(16), nullable=False)
    category_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    category_level: Mapped[int] = mapped_column(SmallInteger, Computed("2", persisted=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class KeywordRule(Base):
    __tablename__ = "keyword_rules"
    __table_args__ = (
        CheckConstraint("flow_type IN ('EXPENSE', 'INCOME')", name="ck_keyword_rules_flow_type"),
        ForeignKeyConstraint(
            ["user_id", "category_id", "flow_type", "category_level"],
            ["categories.user_id", "categories.id", "categories.flow_type", "categories.level"],
            ondelete="CASCADE",
            name="fk_keyword_rules_category",
        ),
        Index("idx_keyword_rules_user", "user_id", "flow_type", desc("priority"), "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    pattern: Mapped[str] = mapped_column(String(128), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    flow_type: Mapped[str] = mapped_column(String(16), nullable=False)
    category_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    category_level: Mapped[int] = mapped_column(SmallInteger, Computed("2", persisted=True))


class PaymentAccountMapping(Base):
    __tablename__ = "payment_account_mappings"
    __table_args__ = (
        CheckConstraint("source IN ('WECHAT', 'ALIPAY')", name="ck_payment_mappings_source"),
        UniqueConstraint("user_id", "source", "raw_pay_method"),
        ForeignKeyConstraint(
            ["user_id", "account_id"],
            ["accounts.user_id", "accounts.id"],
            ondelete="CASCADE",
            name="fk_payment_mapping_account",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    raw_pay_method: Mapped[str] = mapped_column(String(128), nullable=False)
    account_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class TransferAccountMapping(Base):
    __tablename__ = "transfer_account_mappings"
    __table_args__ = (
        CheckConstraint("source IN ('WECHAT', 'ALIPAY')", name="ck_transfer_mappings_source"),
        CheckConstraint("from_account_id <> to_account_id", name="ck_transfer_mappings_distinct_accounts"),
        UniqueConstraint(
            "user_id",
            "source",
            "tx_kind_norm",
            "raw_pay_method",
            "counterparty_norm",
            name="transfer_account_mappings_user_id_source_tx_kind_norm_raw_p_key",
        ),
        ForeignKeyConstraint(
            ["user_id", "from_account_id"],
            ["accounts.user_id", "accounts.id"],
            ondelete="CASCADE",
            name="fk_transfer_mapping_from_account",
        ),
        ForeignKeyConstraint(
            ["user_id", "to_account_id"],
            ["accounts.user_id", "accounts.id"],
            ondelete="CASCADE",
            name="fk_transfer_mapping_to_account",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    tx_kind_norm: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_pay_method: Mapped[str] = mapped_column(String(128), nullable=False)
    counterparty_norm: Mapped[str] = mapped_column(String(128), nullable=False)
    from_account_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    to_account_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Budget(Base):
    __tablename__ = "budgets"
    __table_args__ = (
        CheckConstraint("year_month ~ '^\\d{4}-(0[1-9]|1[0-2])$'", name="ck_budgets_year_month"),
        CheckConstraint("amount_cents > 0", name="ck_budgets_amount_positive"),
        ForeignKeyConstraint(
            ["user_id", "category_l1_id", "budget_category_flow", "budget_category_level"],
            ["categories.user_id", "categories.id", "categories.flow_type", "categories.level"],
            ondelete="CASCADE",
            name="fk_budgets_category",
        ),
        Index("uq_budgets_total", "user_id", "year_month", unique=True, postgresql_where=text("category_l1_id IS NULL")),
        Index("uq_budgets_category", "user_id", "year_month", "category_l1_id", unique=True, postgresql_where=text("category_l1_id IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    year_month: Mapped[str] = mapped_column(CHAR(7), nullable=False)
    category_l1_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    budget_category_flow: Mapped[str | None] = mapped_column(
        String(16),
        Computed("CASE WHEN category_l1_id IS NOT NULL THEN 'EXPENSE' ELSE NULL END", persisted=True),
    )
    budget_category_level: Mapped[int | None] = mapped_column(
        SmallInteger,
        Computed("CASE WHEN category_l1_id IS NOT NULL THEN 1 ELSE NULL END", persisted=True),
    )


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        PrimaryKeyConstraint("user_id", "scope", "idem_key", name="pk_idempotency_keys"),
        Index("idx_idempotency_expires", "expires_at"),
    )

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    scope: Mapped[str] = mapped_column(String(64), nullable=False)
    idem_key: Mapped[str] = mapped_column(String(64), nullable=False)
    request_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    response_status: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    response_body: Mapped[Any] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("NOW() + INTERVAL '7 days'"))
