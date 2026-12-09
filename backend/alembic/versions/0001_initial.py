from __future__ import annotations

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


UPGRADE_STATEMENTS = [
    r"""
    CREATE TABLE users (
        id              BIGSERIAL PRIMARY KEY,
        username        VARCHAR(64) NOT NULL UNIQUE,
        password_hash   VARCHAR(255) NOT NULL,
        created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    r"""
    CREATE TABLE accounts (
        id              BIGSERIAL PRIMARY KEY,
        user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name            VARCHAR(64) NOT NULL,
        account_type    VARCHAR(24) NOT NULL CHECK (account_type IN ('CASH', 'DEBIT_CARD', 'CREDIT_CARD', 'WECHAT', 'ALIPAY', 'OTHER')),
        initial_balance BIGINT NOT NULL DEFAULT 0,
        current_balance BIGINT NOT NULL DEFAULT 0,
        is_archived     BOOLEAN NOT NULL DEFAULT FALSE,
        created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (user_id, id),
        UNIQUE (user_id, name)
    )
    """,
    "CREATE INDEX idx_accounts_user ON accounts(user_id)",
    r"""
    CREATE TABLE categories (
        id              BIGSERIAL PRIMARY KEY,
        user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        parent_id       BIGINT,
        level           SMALLINT NOT NULL CHECK (level IN (1, 2)),
        name            VARCHAR(64) NOT NULL,
        flow_type       VARCHAR(16) NOT NULL CHECK (flow_type IN ('EXPENSE', 'INCOME')),
        sort_order      INT NOT NULL DEFAULT 0,
        is_system       BOOLEAN NOT NULL DEFAULT FALSE,
        is_archived     BOOLEAN NOT NULL DEFAULT FALSE,
        created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        parent_level    SMALLINT GENERATED ALWAYS AS (CASE WHEN parent_id IS NOT NULL THEN 1 ELSE NULL END) STORED,
        CHECK ((level = 1 AND parent_id IS NULL) OR (level = 2 AND parent_id IS NOT NULL)),
        UNIQUE (user_id, id),
        UNIQUE (user_id, id, flow_type, level),
        UNIQUE (user_id, flow_type, parent_id, name),
        FOREIGN KEY (user_id, parent_id, flow_type, parent_level)
            REFERENCES categories(user_id, id, flow_type, level) ON DELETE RESTRICT
    )
    """,
    "CREATE UNIQUE INDEX uq_categories_l1 ON categories(user_id, flow_type, name) WHERE parent_id IS NULL",
    "CREATE INDEX idx_categories_user_parent ON categories(user_id, parent_id)",
    r"""
    CREATE TABLE import_batches (
        id              BIGSERIAL PRIMARY KEY,
        user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        source          VARCHAR(16) NOT NULL CHECK (source IN ('WECHAT', 'ALIPAY')),
        filename        VARCHAR(255) NOT NULL,
        status          VARCHAR(16) NOT NULL CHECK (status IN ('PREVIEW', 'COMMITTED', 'ROLLED_BACK')),
        total_rows      INT NOT NULL DEFAULT 0,
        invalid_rows    INT NOT NULL DEFAULT 0,
        imported_rows   INT NOT NULL DEFAULT 0,
        skipped_rows    INT NOT NULL DEFAULT 0,
        expires_at      TIMESTAMPTZ NOT NULL DEFAULT NOW() + INTERVAL '24 hours',
        created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        committed_at    TIMESTAMPTZ,
        rolled_back_at  TIMESTAMPTZ,
        UNIQUE (user_id, id)
    )
    """,
    "CREATE INDEX idx_import_batches_user ON import_batches(user_id, created_at DESC)",
    r"""
    CREATE TABLE transactions (
        id                       BIGSERIAL PRIMARY KEY,
        user_id                  BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        tx_type                  VARCHAR(16) NOT NULL CHECK (tx_type IN ('EXPENSE', 'INCOME', 'REFUND', 'TRANSFER')),
        amount_cents             BIGINT NOT NULL CHECK (amount_cents > 0),
        account_id               BIGINT NOT NULL,
        to_account_id            BIGINT,
        category_id              BIGINT,
        occurred_at              TIMESTAMPTZ NOT NULL,
        merchant                 VARCHAR(128) NOT NULL DEFAULT '',
        note                     VARCHAR(255) NOT NULL DEFAULT '',
        source                   VARCHAR(16) NOT NULL DEFAULT 'MANUAL' CHECK (source IN ('MANUAL', 'WECHAT', 'ALIPAY')),
        external_tx_id           VARCHAR(160),
        parent_external_tx_id    VARCHAR(160),
        refund_of_transaction_id BIGINT,
        import_batch_id          BIGINT,
        import_staging_id        BIGINT,
        import_fingerprint       CHAR(64),
        created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        tx_category_flow         VARCHAR(16) GENERATED ALWAYS AS (
            CASE WHEN tx_type IN ('EXPENSE', 'REFUND') THEN 'EXPENSE'
                 WHEN tx_type = 'INCOME' THEN 'INCOME'
                 ELSE NULL END
        ) STORED,
        tx_category_level        SMALLINT GENERATED ALWAYS AS (
            CASE WHEN category_id IS NOT NULL THEN 2 ELSE NULL END
        ) STORED,
        refund_target_type       VARCHAR(16),
        CHECK (
            (tx_type = 'TRANSFER' AND to_account_id IS NOT NULL AND to_account_id <> account_id AND category_id IS NULL)
            OR
            (tx_type IN ('EXPENSE', 'INCOME', 'REFUND') AND to_account_id IS NULL AND category_id IS NOT NULL)
        ),
        CHECK (parent_external_tx_id IS NULL OR tx_type = 'REFUND'),
        CHECK (
            (refund_of_transaction_id IS NULL AND refund_target_type IS NULL)
            OR
            (refund_of_transaction_id IS NOT NULL AND refund_target_type = 'EXPENSE' AND tx_type = 'REFUND' AND refund_of_transaction_id <> id)
        ),
        UNIQUE (user_id, id),
        UNIQUE (user_id, id, tx_type),
        FOREIGN KEY (user_id, account_id) REFERENCES accounts(user_id, id) ON DELETE RESTRICT,
        FOREIGN KEY (user_id, to_account_id) REFERENCES accounts(user_id, id) ON DELETE RESTRICT,
        FOREIGN KEY (user_id, category_id, tx_category_flow, tx_category_level)
            REFERENCES categories(user_id, id, flow_type, level) ON DELETE RESTRICT,
        FOREIGN KEY (user_id, import_batch_id) REFERENCES import_batches(user_id, id) ON DELETE RESTRICT,
        FOREIGN KEY (user_id, refund_of_transaction_id, refund_target_type)
            REFERENCES transactions(user_id, id, tx_type) ON DELETE SET NULL (refund_of_transaction_id, refund_target_type)
    )
    """,
    "CREATE UNIQUE INDEX uq_transactions_external ON transactions(user_id, source, external_tx_id) WHERE external_tx_id IS NOT NULL",
    "CREATE INDEX idx_transactions_user_time ON transactions(user_id, occurred_at DESC)",
    "CREATE INDEX idx_transactions_user_cat_time ON transactions(user_id, category_id, occurred_at)",
    "CREATE INDEX idx_transactions_user_parent_ext ON transactions(user_id, source, external_tx_id)",
    "CREATE INDEX idx_transactions_batch ON transactions(user_id, import_batch_id) WHERE import_batch_id IS NOT NULL",
    r"""
    CREATE TABLE import_staging_rows (
        id                             BIGSERIAL PRIMARY KEY,
        user_id                        BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        batch_id                       BIGINT NOT NULL,
        row_index                      INT NOT NULL,
        tx_type                        VARCHAR(16) NOT NULL CHECK (tx_type IN ('EXPENSE', 'INCOME', 'REFUND', 'TRANSFER')),
        amount_cents                   BIGINT NOT NULL CHECK (amount_cents > 0),
        occurred_at                    TIMESTAMPTZ NOT NULL,
        merchant                       VARCHAR(128) NOT NULL DEFAULT '',
        item_desc                      VARCHAR(255) NOT NULL DEFAULT '',
        raw_tx_kind                    VARCHAR(64) NOT NULL DEFAULT '',
        raw_pay_method                 VARCHAR(128) NOT NULL DEFAULT '',
        raw_platform_cat               VARCHAR(64) NOT NULL DEFAULT '',
        external_tx_id                 VARCHAR(160) NOT NULL,
        parent_external_tx_id          VARCHAR(160),
        is_hash_id                     BOOLEAN NOT NULL DEFAULT FALSE,
        id_collision                   BOOLEAN NOT NULL DEFAULT FALSE,
        suggested_account_id           BIGINT,
        suggested_to_account_id        BIGINT,
        suggested_category_id          BIGINT,
        suggested_refund_of_id         BIGINT,
        suggested_refund_of_staging_id BIGINT,
        match_source                   VARCHAR(24) NOT NULL CHECK (match_source IN ('MERCHANT_RULE', 'KEYWORD_RULE', 'PLATFORM_MAP', 'REFUND_TRACE', 'UNCONFIRMED', 'TRANSFER')),
        is_duplicate                   BOOLEAN NOT NULL DEFAULT FALSE,
        suggested_refund_target_type   VARCHAR(16),
        CHECK (
            (suggested_refund_of_id IS NULL AND suggested_refund_target_type IS NULL)
            OR
            (suggested_refund_of_id IS NOT NULL AND suggested_refund_target_type = 'EXPENSE' AND tx_type = 'REFUND')
        ),
        CHECK (suggested_refund_of_staging_id IS NULL OR (tx_type = 'REFUND' AND suggested_refund_of_staging_id <> id)),
        CHECK (NOT (suggested_refund_of_id IS NOT NULL AND suggested_refund_of_staging_id IS NOT NULL)),
        UNIQUE (user_id, batch_id, id),
        FOREIGN KEY (user_id, batch_id) REFERENCES import_batches(user_id, id) ON DELETE CASCADE,
        FOREIGN KEY (user_id, suggested_account_id) REFERENCES accounts(user_id, id) ON DELETE SET NULL (suggested_account_id),
        FOREIGN KEY (user_id, suggested_to_account_id) REFERENCES accounts(user_id, id) ON DELETE SET NULL (suggested_to_account_id),
        FOREIGN KEY (user_id, suggested_category_id) REFERENCES categories(user_id, id) ON DELETE SET NULL (suggested_category_id),
        FOREIGN KEY (user_id, suggested_refund_of_id, suggested_refund_target_type)
            REFERENCES transactions(user_id, id, tx_type) ON DELETE SET NULL (suggested_refund_of_id, suggested_refund_target_type),
        FOREIGN KEY (user_id, batch_id, suggested_refund_of_staging_id)
            REFERENCES import_staging_rows(user_id, batch_id, id) ON DELETE SET NULL (suggested_refund_of_staging_id)
    )
    """,
    "CREATE INDEX idx_staging_batch ON import_staging_rows(user_id, batch_id, row_index)",
    r"""
    ALTER TABLE transactions
        ADD CONSTRAINT fk_transactions_import_staging
        FOREIGN KEY (user_id, import_batch_id, import_staging_id)
        REFERENCES import_staging_rows(user_id, batch_id, id)
        ON DELETE SET NULL (import_staging_id)
    """,
    r"""
    CREATE TABLE merchant_rules (
        id              BIGSERIAL PRIMARY KEY,
        user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        merchant_norm   VARCHAR(128) NOT NULL,
        flow_type       VARCHAR(16) NOT NULL CHECK (flow_type IN ('EXPENSE', 'INCOME')),
        category_id     BIGINT NOT NULL,
        category_level  SMALLINT GENERATED ALWAYS AS (2) STORED,
        updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (user_id, merchant_norm, flow_type),
        FOREIGN KEY (user_id, category_id, flow_type, category_level)
            REFERENCES categories(user_id, id, flow_type, level) ON DELETE CASCADE
    )
    """,
    r"""
    CREATE TABLE keyword_rules (
        id              BIGSERIAL PRIMARY KEY,
        user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        pattern         VARCHAR(128) NOT NULL,
        priority        INT NOT NULL DEFAULT 100,
        flow_type       VARCHAR(16) NOT NULL CHECK (flow_type IN ('EXPENSE', 'INCOME')),
        category_id     BIGINT NOT NULL,
        category_level  SMALLINT GENERATED ALWAYS AS (2) STORED,
        FOREIGN KEY (user_id, category_id, flow_type, category_level)
            REFERENCES categories(user_id, id, flow_type, level) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX idx_keyword_rules_user ON keyword_rules(user_id, flow_type, priority DESC, id ASC)",
    r"""
    CREATE TABLE payment_account_mappings (
        id              BIGSERIAL PRIMARY KEY,
        user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        source          VARCHAR(16) NOT NULL CHECK (source IN ('WECHAT', 'ALIPAY')),
        raw_pay_method  VARCHAR(128) NOT NULL,
        account_id      BIGINT NOT NULL,
        updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (user_id, source, raw_pay_method),
        FOREIGN KEY (user_id, account_id) REFERENCES accounts(user_id, id) ON DELETE CASCADE
    )
    """,
    r"""
    CREATE TABLE transfer_account_mappings (
        id                BIGSERIAL PRIMARY KEY,
        user_id           BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        source            VARCHAR(16) NOT NULL CHECK (source IN ('WECHAT', 'ALIPAY')),
        tx_kind_norm      VARCHAR(64) NOT NULL,
        raw_pay_method    VARCHAR(128) NOT NULL,
        counterparty_norm VARCHAR(128) NOT NULL,
        from_account_id   BIGINT NOT NULL,
        to_account_id     BIGINT NOT NULL,
        updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CHECK (from_account_id <> to_account_id),
        UNIQUE (user_id, source, tx_kind_norm, raw_pay_method, counterparty_norm),
        FOREIGN KEY (user_id, from_account_id) REFERENCES accounts(user_id, id) ON DELETE CASCADE,
        FOREIGN KEY (user_id, to_account_id) REFERENCES accounts(user_id, id) ON DELETE CASCADE
    )
    """,
    r"""
    CREATE TABLE budgets (
        id                    BIGSERIAL PRIMARY KEY,
        user_id               BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        year_month            CHAR(7) NOT NULL CHECK (year_month ~ '^\d{4}-(0[1-9]|1[0-2])$'),
        category_l1_id        BIGINT,
        amount_cents          BIGINT NOT NULL CHECK (amount_cents > 0),
        updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        budget_category_flow  VARCHAR(16) GENERATED ALWAYS AS (CASE WHEN category_l1_id IS NOT NULL THEN 'EXPENSE' ELSE NULL END) STORED,
        budget_category_level SMALLINT GENERATED ALWAYS AS (CASE WHEN category_l1_id IS NOT NULL THEN 1 ELSE NULL END) STORED,
        FOREIGN KEY (user_id, category_l1_id, budget_category_flow, budget_category_level)
            REFERENCES categories(user_id, id, flow_type, level) ON DELETE CASCADE
    )
    """,
    "CREATE UNIQUE INDEX uq_budgets_total ON budgets(user_id, year_month) WHERE category_l1_id IS NULL",
    "CREATE UNIQUE INDEX uq_budgets_category ON budgets(user_id, year_month, category_l1_id) WHERE category_l1_id IS NOT NULL",
    r"""
    CREATE TABLE idempotency_keys (
        user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        scope           VARCHAR(64) NOT NULL,
        idem_key        VARCHAR(64) NOT NULL,
        request_hash    CHAR(64) NOT NULL,
        response_status SMALLINT NOT NULL,
        response_body   JSONB NOT NULL,
        created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        expires_at      TIMESTAMPTZ NOT NULL DEFAULT NOW() + INTERVAL '7 days',
        PRIMARY KEY (user_id, scope, idem_key)
    )
    """,
    "CREATE INDEX idx_idempotency_expires ON idempotency_keys(expires_at)",
]


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for table_name in (
        "idempotency_keys",
        "budgets",
        "transfer_account_mappings",
        "payment_account_mappings",
        "keyword_rules",
        "merchant_rules",
        "import_staging_rows",
        "transactions",
        "import_batches",
        "categories",
        "accounts",
        "users",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table_name} CASCADE")
