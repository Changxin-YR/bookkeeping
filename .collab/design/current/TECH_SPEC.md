# TECH_SPEC — 架构、数据库 DDL、解析引擎与部署规格 v2.0

## 1. 技术栈选型（成熟开源、零造轮子）

| 层级 | 选型 | 理由 |
| :--- | :--- | :--- |
| 后端框架 | **Python 3.12 + FastAPI + Pydantic v2 + Uvicorn** | 类型清晰、CSV/XLSX 解析生态最强 |
| 数据库与迁移 | **PostgreSQL 16 + SQLAlchemy 2.0 + Alembic** | 严格 `BIGINT`、行锁 `FOR UPDATE`、复合外键与 PG16 `ON DELETE SET NULL (col)`、`TIMESTAMPTZ` 原生可靠 |
| 账单解析库 | Python 标准库 `csv` + **`openpyxl`**（`.xlsx`） | 兼容新版微信 `.xlsx` 与旧版/支付宝 `.csv`，流式读取 |
| 鉴权与加密 | `pwdlib[argon2]` + `PyJWT` (HS256) | 无状态 Bearer Token + HTTPS，无冗余 OAuth/RBAC |
| 前端框架 | **Vue 3 + TypeScript + Vite + Pinia + Vue Router** | 单套代码同时输出桌面网页端与安卓端 |
| UI 与图表 | **Tailwind CSS + ECharts** | 轻量可控、无广告无冗余重组件库 |
| 安卓打包 | **Capacitor 6 (`@capacitor/android`, `@capacitor/app`, `@capacitor/status-bar`, `@capacitor/keyboard`, `@capacitor/preferences`)** | 标准 WebView 容器，原生接管返回键、安全区、软键盘、凭证持久化 |
| 部署与备份 | **Docker Compose (PostgreSQL + FastAPI + Nginx)** + 每日 `pg_dump` cron | 单机自有服务器一键起停与全量备份 |

**编码原则（反冗余防御性编程）**：
* 参数格式校验统一由 Pydantic Schema 与 PostgreSQL 声明式约束承担，业务函数内部不重复写无意义的判空兜底。
* 解析器遇到结构破坏（缺必需列、金额超两位小数、文件超限）直接抛出明确领域异常（`400/413/422`），严禁静默截断或填默认假值。
* 不提前编写 v2 抽象层、插件框架或未使用的字段/接口。

---

## 2. 仓库目录结构

```text
bookkeeping/
├── backend/
│   ├── app/
│   │   ├── main.py                # FastAPI 入口、全局异常处理、CORS 白名单、启动配置校验
│   │   ├── config.py              # 环境变量配置 (DATABASE_URL, JWT_SECRET, JWT_EXPIRE_DAYS, CORS_ALLOW_ORIGINS, TZ=Asia/Shanghai)
│   │   ├── db.py                  # SQLAlchemy Engine / Session
│   │   ├── models.py              # ORM 模型（与 DDL 1:1 对应）
│   │   ├── errors.py              # 统一领域异常与稳定错误码注册表
│   │   ├── schemas/               # Pydantic 请求/响应契约
│   │   ├── routers/               # auth, accounts, categories, transactions, imports, stats, budgets
│   │   ├── services/
│   │   │   ├── ledger.py          # 流水增删改、行锁顺序、幂等键与账户余额原子联动引擎
│   │   │   ├── stats.py           # 共享 TransactionScope 查询与唯一统计/预算聚合引擎
│   │   │   ├── categorizer.py     # 四级确定性归类管线（纯子串关键词，无正则）
│   │   │   └── import_service.py  # 预览暂存(TTL)、权威校验入库、整批撤销与指纹比对
│   │   ├── parsers/               # 双平台物理隔离解析器
│   │   │   ├── base.py            # 公共数据结构与清洗纯函数（严格 Decimal 转分、时间/Excel 日期解析）
│   │   │   ├── wechat.py          # 微信 .xlsx / .csv 独立解析器
│   │   │   └── alipay.py          # 支付宝 .csv 独立解析器
│   │   └── cli.py                 # 命令行工具：seed-user / seed-defaults / cleanup-expired
│   ├── alembic/                   # 数据库迁移脚本
│   ├── tests/
│   │   ├── fixtures/bills/        # 版本化脱敏账单夹具与人工标注真值（供 AC-IMP-01~06 复用）
│   │   └── ...                    # pytest 单元、并发、隔离与集成测试
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── api/                   # axios 实例（鉴权拦截、401 清理跳转、动态 serverUrl 切换清态）
│   │   ├── stores/                # auth, accounts, categories
│   │   ├── utils/                 # money.ts (分↔元), time.ts (UTC+8), idempotency.ts
│   │   ├── layouts/               # MobileLayout.vue, DesktopLayout.vue
│   │   ├── pages/                 # Login, Dashboard, Transactions, Record, Imports, Budgets, Accounts, Categories
│   │   └── components/            # CategoryPicker, BudgetBar, TxListItem, etc.
│   ├── capacitor.config.ts
│   ├── android/                   # Capacitor 安卓工程（debug/release 分离 network_security_config）
│   ├── package.json
│   └── Dockerfile
└── deploy/
    ├── docker-compose.yml         # postgres + backend + nginx(frontend)
    ├── nginx.conf                 # HTTPS 反代 + SPA fallback
    └── backup.sh                  # 每日 pg_dump 全量压缩备份 + 清理过期幂等键与预览批次
```

---

## 3. 数据库表结构（PostgreSQL 16 DDL）

**全局硬约束**：
* 所有金额列均为 `BIGINT`（分），严禁 `FLOAT`/`DOUBLE`/`NUMERIC`。
* 所有时间列为 `TIMESTAMPTZ`，固定使用 `Asia/Shanghai`（UTC+8）解释与切分。
* **数据库级租户隔离**：所有用户拥有表提供 `UNIQUE (user_id, id)`，全部业务外键采用复合外键 `(user_id, ref_id)`，从数据库层杜绝跨用户引用。
* **数据库级分类层级约束**：通过生成列 + 复合外键 `(user_id, category_id, flow_type, level)` 声明式强制：父分类必须同用户同方向且为 `level=1`；流水只能挂 `level=2` 且方向匹配；预算只能挂 `level=1` 且 `flow_type='EXPENSE'`（零触发器）。
* **外键删除策略**：仅 `transactions` 对账户/分类保持 `ON DELETE RESTRICT`；辅助规则/映射/预算表采用 `ON DELETE CASCADE`（无历史流水即可物理删除，不出现脏外键冲突）；有子分类的 L1 由自引用 `ON DELETE RESTRICT` 保护。

```sql
-- 1. 用户表（关闭公开注册，由 CLI 初始化）
CREATE TABLE users (
    id              BIGSERIAL PRIMARY KEY,
    username        VARCHAR(64) NOT NULL UNIQUE,
    password_hash   VARCHAR(255) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. 账户表
CREATE TABLE accounts (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name            VARCHAR(64) NOT NULL,
    account_type    VARCHAR(24) NOT NULL CHECK (account_type IN ('CASH', 'DEBIT_CARD', 'CREDIT_CARD', 'WECHAT', 'ALIPAY', 'OTHER')),
    initial_balance BIGINT NOT NULL DEFAULT 0,   -- 期初余额（分）
    current_balance BIGINT NOT NULL DEFAULT 0,   -- 实时余额（分），仅由 ledger 事务维护
    is_archived     BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, id),
    UNIQUE (user_id, name)
);
CREATE INDEX idx_accounts_user ON accounts(user_id);

-- 3. 两级分类表（声明式强制两级结构与同用户同方向父子关系）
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
);
CREATE UNIQUE INDEX uq_categories_l1 ON categories(user_id, flow_type, name) WHERE parent_id IS NULL;
CREATE INDEX idx_categories_user_parent ON categories(user_id, parent_id);

-- 4. 导入批次表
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
);
CREATE INDEX idx_import_batches_user ON import_batches(user_id, created_at DESC);

-- 5. 正式流水表（核心账本）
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
    parent_external_tx_id    VARCHAR(160),       -- 退款对应的原始平台订单号
    refund_of_transaction_id BIGINT,             -- 高置信度关联的原消费流水 ID
    import_batch_id          BIGINT,
    import_staging_id        BIGINT,
    import_fingerprint       CHAR(64),           -- 导入时核心财务字段 SHA-256，用于撤销防篡改校验
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- 生成列：强制流水只能指向同用户、同方向、level=2 的二级分类
    tx_category_flow         VARCHAR(16) GENERATED ALWAYS AS (
        CASE WHEN tx_type IN ('EXPENSE', 'REFUND') THEN 'EXPENSE'
             WHEN tx_type = 'INCOME' THEN 'INCOME'
             ELSE NULL END
    ) STORED,
    tx_category_level        SMALLINT GENERATED ALWAYS AS (
        CASE WHEN category_id IS NOT NULL THEN 2 ELSE NULL END
    ) STORED,
    -- 普通可空列 + CHECK（PG16 禁止含生成列的外键用 ON DELETE SET NULL；删除原消费时两列同时置空）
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
);
CREATE UNIQUE INDEX uq_transactions_external
    ON transactions(user_id, source, external_tx_id)
    WHERE external_tx_id IS NOT NULL;
CREATE INDEX idx_transactions_user_time ON transactions(user_id, occurred_at DESC);
CREATE INDEX idx_transactions_user_cat_time ON transactions(user_id, category_id, occurred_at);
CREATE INDEX idx_transactions_user_parent_ext ON transactions(user_id, source, external_tx_id);
CREATE INDEX idx_transactions_batch ON transactions(user_id, import_batch_id) WHERE import_batch_id IS NOT NULL;

-- 6. 导入预览暂存行表（隔离预览数据，带 user_id 复合外键；COMMITTED/ROLLED_BACK 批次的暂存行保留作谱系审计，仅 PREVIEW 过期/放弃时级联删除）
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
    suggested_refund_of_id         BIGINT,       -- 已入库原消费 transactions.id
    suggested_refund_of_staging_id BIGINT,       -- 同批次原消费 import_staging_rows.id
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
);
CREATE INDEX idx_staging_batch ON import_staging_rows(user_id, batch_id, row_index);

-- 为 transactions.import_staging_id 补充正式谱系复合外键（因表 5 与表 6 相互引用，在表 6 创建后追加）
ALTER TABLE transactions
    ADD CONSTRAINT fk_transactions_import_staging
    FOREIGN KEY (user_id, import_batch_id, import_staging_id)
    REFERENCES import_staging_rows(user_id, batch_id, id)
    ON DELETE SET NULL (import_staging_id);

-- 7. 商户默认分类记忆表（归类优先级 1）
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
);

-- 8. 关键词规则表（归类优先级 2，纯子串不区分大小写，无正则 ReDoS 风险）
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
);
CREATE INDEX idx_keyword_rules_user ON keyword_rules(user_id, flow_type, priority DESC, id ASC);

-- 9. 单边支付方式 -> 系统账户映射表（仅用于 EXPENSE/INCOME/REFUND）
CREATE TABLE payment_account_mappings (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    source          VARCHAR(16) NOT NULL CHECK (source IN ('WECHAT', 'ALIPAY')),
    raw_pay_method  VARCHAR(128) NOT NULL,
    account_id      BIGINT NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, source, raw_pay_method),
    FOREIGN KEY (user_id, account_id) REFERENCES accounts(user_id, id) ON DELETE CASCADE
);

-- 10. 双边转账账户映射表（专用于 TRANSFER 自动回填转出/转入双边账户）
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
);

-- 11. 月度预算表（category_l1_id IS NULL 为月度总预算；NOT NULL 声明式强制为支出一级分类）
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
);
CREATE UNIQUE INDEX uq_budgets_total ON budgets(user_id, year_month) WHERE category_l1_id IS NULL;
CREATE UNIQUE INDEX uq_budgets_category ON budgets(user_id, year_month, category_l1_id) WHERE category_l1_id IS NOT NULL;

-- 12. 写接口幂等键表（保留 7 天，不随流水删除级联清除）
CREATE TABLE idempotency_keys (
    user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scope           VARCHAR(64) NOT NULL,        -- 如 'TX_CREATE', 'IMPORT_COMMIT:8', 'IMPORT_ROLLBACK:8'
    idem_key        VARCHAR(64) NOT NULL,
    request_hash    CHAR(64) NOT NULL,           -- 规范化 JSON payload SHA-256
    response_status SMALLINT NOT NULL,
    response_body   JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at      TIMESTAMPTZ NOT NULL DEFAULT NOW() + INTERVAL '7 days',
    PRIMARY KEY (user_id, scope, idem_key)
);
CREATE INDEX idx_idempotency_expires ON idempotency_keys(expires_at);
```

---

## 4. 核心引擎设计

### 4.1 账户余额原子联动、锁顺序与幂等（`services/ledger.py`）
* **余额影响函数** `balance_deltas(tx) -> dict[account_id, delta_cents]`：
  * `EXPENSE`: `{account_id: -amount_cents}`
  * `INCOME` / `REFUND`: `{account_id: +amount_cents}`
  * `TRANSFER`: `{account_id: -amount_cents, to_account_id: +amount_cents}`
* **严格锁顺序（杜绝余额漂移与死锁）**：
  1. **单笔 `PUT` / `DELETE`**：先执行 `SELECT ... FROM transactions WHERE user_id = :uid AND id = :id FOR UPDATE` 锁定目标流水并读取最终 `old_tx`；再收集 `old_tx` 与 `new_tx` 涉及的全部 `account_id` 去重按 **升序** `FOR UPDATE` 锁定；最后更新流水与 `accounts.current_balance`。
  2. **导入 `commit`（两阶段确定性插入）**：先 `SELECT ... FROM import_batches WHERE user_id = :uid AND id = :bid FOR UPDATE`；校验未过期且状态为 `PREVIEW`；校验全部提交行后，在单事务内分两步插入：
     * **Pass 1**：先插入所有非 `REFUND` 行（`EXPENSE`/`INCOME`/`TRANSFER`），记录 `staging_id -> inserted_tx_id` 与 `external_tx_id -> inserted_tx_id` 映射；
     * **Pass 2**：再插入所有 `REFUND` 行，按优先级解析 `refund_of_transaction_id`：① 若 `suggested_refund_of_staging_id` 在 Pass 1 成功入库则取其新 `tx_id`；② 否则若 `suggested_refund_of_id` 仍存在且为同用户 `EXPENSE` 则取之；③ 否则按 `parent_external_tx_id` 查同用户 `transactions(source, external_tx_id, tx_type='EXPENSE')`；均未命中则置 `NULL`。
     * 最后按 `account_id ASC` 锁账户并应用本次所有实际插入行的净余额增量。
  3. **批次 `rollback`**：先锁 `import_batches` 行 (`FOR UPDATE`) $\rightarrow$ 按 `id ASC` 锁定该批次全部 `transactions` (`FOR UPDATE`) $\rightarrow$ 校验未篡改（见下方）$\rightarrow$ 按 `account_id ASC` 锁定全部受影响账户 (`FOR UPDATE`) $\rightarrow$ 删除流水、反向冲销余额并置批次为 `ROLLED_BACK`。
* **批次撤销防篡改语义**：
  * `import_fingerprint = sha256(f"{tx_type}|{amount_cents}|{account_id}|{to_account_id or ''}|{category_id or ''}|{int(occurred_at.timestamp())}")`。
  * 撤销时校验：`len(rows) == batch.imported_rows` 且每行当前计算出的指纹等于 `row.import_fingerprint`。只要任意一行被手动修改或删除，整体回滚事务并返回 `409 BATCH_MUTATED`（`detail: {"expected_rows": N, "actual_rows": M, "mutated_transaction_ids": [...]}`），批次保持 `COMMITTED`，绝不做破坏性部分删除。
* **归档对象写保护**：
  * 新建流水、导入 commit、保存规则/映射、设置预算均强制校验目标账户与分类 `is_archived == False`，否则返回 `409 RESOURCE_ARCHIVED`。
  * `PUT /transactions/{id}` 修改历史流水时，若新值与原流水上的归档账户/分类 ID 相同，允许保留；若尝试新指向其他归档对象，返回 `409 RESOURCE_ARCHIVED`。
* **幂等键机制**：
  * `POST /transactions`、`POST /imports/{id}/commit`、`POST /imports/{id}/rollback` 支持 `Idempotency-Key` Header。
  * 计算规范化请求体 `request_hash`：同 `(user_id, scope, idem_key)` 且同 `request_hash` 直接返回缓存的 `(response_status, response_body)`；不同 `request_hash` 返回 `409 IDEMPOTENCY_KEY_REUSED`。过期记录由 `cli.py cleanup-expired` 随每日备份任务清理。

### 4.2 微信 & 支付宝双平台物理隔离解析器（`parsers/`）
* **资源上限与并发边界（归属 T003 实现）**：
  * 单文件大小 `<= 10 MB`（超出返回 `413 FILE_TOO_LARGE`）；
  * 最大扫描行数 `<= 10,000`（超出返回 `422 TOO_MANY_ROWS`）；
  * 最大单元格总数 `<= 300,000`（超出返回 `422 TOO_MANY_CELLS`）；
  * 单次解析截止时间 `15s`（在行迭代循环内检查 `time.monotonic() > deadline`，超时立即中止、回滚暂存事务并返回 `408 PARSE_TIMEOUT`）；
  * 单用户同时进行中的预览解析上限为 `2`（进程内按 `user_id` 维护轻量并发计数器，超限返回 `429 TOO_MANY_CONCURRENT_IMPORTS`）。
  * CSV 采用流式行迭代器读取；XLSX 采用 `openpyxl(read_only=True, data_only=True)`。解析失败自动回滚暂存事务。
* **通用预处理（`parsers/base.py`）**：
  * **CSV 解码**：依次尝试 `utf-8-sig` $\rightarrow$ `gb18030`，失败报 `400 UNSUPPORTED_ENCODING`。
  * **文本清洗**：去除首尾空白、`\t`、全角空格 `\u3000`、零宽字符。
  * **严格金额转分**：去除 `¥`/`￥`/`,`/空格；转为 `Decimal`，禁止 `NaN`/`Infinity` 与负数（绝对值前记录符号）；校验 `(d * 100) == (d * 100).to_integral_value()`，超过两位小数直接报 `400 INVALID_AMOUNT_PRECISION`（附 `row_index` 与原始值）；零金额行按无效行剔除计入 `invalid_rows`。
  * **时间解析**：支持 Python `datetime`/`date`（XLSX 原生单元格）、Excel 序列号数值（按 workbook `epoch` 转换）及常见字符串（`YYYY-MM-DD HH:MM:SS`、`YYYY/M/D H:MM`、ISO-8601）；若已带时区偏移则转换为 `Asia/Shanghai`，无时区则附加 `ZoneInfo("Asia/Shanghai")`。
* **必需列与可选列别名矩阵（缺失必需列直接报 `400 MISSING_REQUIRED_COLUMNS`）**：

| 逻辑字段 | 必需 | 微信（`.xlsx`/`.csv`）列名别名 | 支付宝（`.csv`）列名别名 |
| :--- | :--- | :--- | :--- |
| 交易时间 | 是 | `交易时间` | `交易时间`, `付款时间` |
| 收支方向 | 是 | `收/支` | `收/支` |
| 金额 | 是 | `金额(元)`, `金额` | `金额`, `金额(元)` |
| 交易状态 | 是 | `当前状态` | `交易状态` |
| 交易单号 | 是 | `交易单号` | `交易订单号`, `交易号` |
| 交易对方 | 是 | `交易对方` | `交易对方` |
| 支付方式 | 是 | `支付方式` | `收/付款方式`, `支付方式` |
| 交易类型/分类 | 是 | `交易类型` | `交易分类` |
| 商户单号 | 否 | `商户单号` | `商家订单号`, `商户订单号` |
| 商品说明 | 否 | `商品`, `商品说明` | `商品说明`, `商品名称` |
| 备注 | 否 | `备注` | `备注` |

* **动态表头锚定**：扫描前 50 行，匹配到全部**必需列**即锁定表头并记录列索引；未找到报 `400 MISSING_REQUIRED_COLUMNS`（列明缺失字段）。丢弃表头前说明行与支付宝尾部 `---` 注释块。
* **原消费行 vs 退款行 vs 转账行的确定性判定**：
  * **微信（`parsers/wechat.py`）**：
    1. 剔除无效：`当前状态` 命中 `交易关闭 / 支付失败 / 等待付款 / 已撤销`。
    2. **退款行（`REFUND`）**：`收/支` 为 `收入` 或 `/` 且 `交易类型` 包含 `退款`（例如“微信红包退款”“商户消费退款”“美团退款”）。**原消费行**即使 `当前状态` 为“已全额退款/已部分退款”，因其 `收/支 == '支出'`，必须保留为 `EXPENSE`，由对应的退款行冲抵。
    3. **内部划转（`TRANSFER`）**：非退款且（`收/支` 为 `/` / `中性交易`，或 `交易类型` 命中 `零钱提现 / 零钱充值 / 转入零钱通 / 零钱通转出 / 信用卡还款 / 亲属卡还款`）。
    4. 其余：`收/支 == '支出'` $\rightarrow$ `EXPENSE`；`收/支 == '收入'` $\rightarrow$ `INCOME`。
  * **支付宝（`parsers/alipay.py`）**：
    1. 剔除无效：`交易状态` 命中 `交易关闭 / 等待付款 / 支付失败 / 已撤销`。
    2. **退款行（`REFUND`）**：`交易状态` 为 `退款成功` 或（`收/支 == '不计收支'` 且 `商品说明` 以 `退款-` 开头）。原消费行（`收/支 == '支出'`，即使状态显示“退款成功/已退款”）保留为 `EXPENSE`。
    3. **内部划转（`TRANSFER`）**：非退款且 `收/支 == '不计收支'`（余额宝转入转出、提现、花呗/信用卡还款、理财转入转出等）。
    4. 其余：`收/支 == '支出'` $\rightarrow$ `EXPENSE`；`收/支 == '收入'` $\rightarrow$ `INCOME`。
* **跨文件稳定 `external_tx_id` 构造规则（严禁使用文件行序 `:seq`）**：
  * 定义 `clean_id(val)`：清洗后若为空或仅含 `/`、`-` 视为无单号。
  * **非退款行**：
    * 有 `tx_no`：`f"{'TRANSFER' if tx_type=='TRANSFER' else 'PAY'}:{tx_no}"`；
    * 无 `tx_no`：`f"HASH:{sha256(source|occurred_at_iso|tx_type|amount_cents|merchant|item_desc|raw_pay_method)}"`，标记 `is_hash_id = true`。
  * **退款行**：
    * `parent_external_tx_id = f"PAY:{tx_no}"`（若 `tx_no` 有效）；
    * 若 `merchant_order_no` 有效且与 `tx_no` 不同（部分退款常带独立退款请求号）：`f"REFUND:{tx_no}:{merchant_order_no}:{amount_cents}"`；
    * 否则：`f"REFUND:{tx_no}:{int(occurred_at.timestamp())}:{amount_cents}"`（无 `tx_no` 则走 `HASH:`）。
  * **同文件碰撞检测**：若同一文件内出现两条完全相同 `external_tx_id`，不自动拼序号，而是将碰撞行标记 `id_collision = true`、`match_source = 'UNCONFIRMED'`，在预览页高亮提示人工确认/剔除。

### 4.3 四级确定性归类管线（`services/categorizer.py`）
* **退款原单回溯（仅高置信度）**：仅按 `parent_external_tx_id` 精确匹配：优先查已入库 `transactions`（`source = :source AND external_tx_id = :parent_ext AND tx_type = 'EXPENSE'`），命中则填 `suggested_refund_of_id`；未命中再查同批次 `EXPENSE` 暂存行，命中则填 `suggested_refund_of_staging_id`（两者互斥），同时回填原分类并标 `match_source = 'REFUND_TRACE'`。**不做“最近同商户猜测”**，未命中原单则进入下方 1–4 级管线。
* **1. 商户默认分类记忆（`MERCHANT_RULE`）**：`merchant_norm = re.sub(r'\s+', ' ', merchant.strip()).lower()`，匹配 `merchant_rules(user_id, merchant_norm, flow_type)`。
* **2. 关键词规则（`KEYWORD_RULE`）**：按 `priority DESC, length(pattern) DESC, id ASC` 稳定顺序执行不区分大小写的纯子串匹配（目标文本 `f"{merchant} {item_desc}".lower()`），无正则、无 ReDoS 风险。
* **3. 平台原生分类映射（`PLATFORM_MAP`）**：静态映射表将支付宝 `交易分类` / 微信明确交易类型映射到内置二级分类。
* **4. 兜底待确认（`UNCONFIRMED`）**：个人二维码收付款且无有效商品说明，或前三级均未命中 $\rightarrow$ `suggested_category_id = NULL`，预览页强制置顶。
* **转账账户自动回填**：`TRANSFER` 行按 `(user_id, source, tx_kind_norm, raw_pay_method, counterparty_norm)` 查 `transfer_account_mappings` 自动回填 `suggested_account_id` 与 `suggested_to_account_id`；未命中则置顶待确认双边账户。

### 4.4 共享查询范围与统一统计引擎（`services/stats.py`）
* **共享 `TransactionScope` 契约**：`GET /transactions`、`GET /stats/monthly`、`GET /stats/trend`、`GET /budgets` 全部调用同一个 `build_tx_scope(user_id, month, tx_type, category_l1_id, category_id, account_id, keyword, import_batch_id)`：
  * 月度切分严格按东八区左闭右开 `[YYYY-MM-01 00:00:00+08:00, next_month-01 00:00:00+08:00)`。
  * `account_id` 筛选匹配 `(account_id = :aid OR to_account_id = :aid)`。
  * **永不过滤已归档分类或已归档账户**，保证历史聚合与“三数严格相等”不因归档而破坏。
  * `GET /transactions` 先在同一 `TransactionScope` 上计算**全范围（分页前）** `net_expense_cents` 与 `income_cents`，再分页返回 `items`。
* **预算计算公式**：
  * 当 `budget_cents IS NULL`：`remaining_cents = null`, `usage_percent = null`, `status = 'UNSET'`。
  * 当 `budget_cents > 0`：
    * `spent_cents = net_expense_cents`（来自 `stats/monthly` 同一聚合）
    * `remaining_cents = budget_cents - spent_cents`（数学精确值；当退款使 `spent_cents < 0` 时，`remaining_cents > budget_cents`）
    * `usage_percent = 0.0 if spent_cents <= 0 else round(spent_cents * 100 / budget_cents, 2)`
    * `status = 'OVER' if spent_cents >= budget_cents else ('WARNING' if spent_cents * 100 >= budget_cents * 80 else 'NORMAL')`（全整数比较，零浮点边界误差）。

---

## 5. 鉴权、Capacitor 安卓与部署规格

### 5.1 JWT 生命周期与启动校验
* 算法 `HS256`，必需 claims：`sub`（`str(user.id)`）、`iat`、`exp`、`iss = "bookkeeping"`；校验时钟容忍 `leeway = 30s`。
* 有效期由 `JWT_EXPIRE_DAYS` 控制（默认 `30` 天），v1 不做 refresh token，过期返回 `401 TOKEN_EXPIRED`，客户端清除本地 Token 并跳转 `/login`。
* 服务启动时强制校验 `JWT_SECRET` 存在且长度 `>= 32` 字符，否则直接退出报错（Fail-Fast）。

### 5.2 Capacitor 安卓与 CORS 契约
* `capacitor.config.ts` 固定 `server: { androidScheme: 'https' }`，使安卓 WebView origin 固定为 `https://localhost`。
* **3 种运行模式 Base URL**：
  * Web 网页端：同源相对路径 `/api/v1`；
  * 安卓 Debug 构建（模拟器 `http://10.0.2.2:8000` / 真机局域网 `http://<LAN-IP>:8000`）：在 `android/app/src/debug/res/xml/network_security_config.xml` 允许 cleartext，并配合 `android/app/src/debug/AndroidManifest.xml`；
  * 安卓 Release 构建：`android/app/src/main/res/xml/network_security_config.xml` 强制 `cleartextTrafficPermitted="false"`，前端登录页仅允许 `https://`。
* **后端 CORS 白名单**：通过 `CORS_ALLOW_ORIGINS` 配置（默认含部署域名 + `https://localhost` + `capacitor://localhost` + 本地 Vite 端口），禁止通配符 `*` 配合鉴权头。
* **切换 `serverUrl`**：修改并保存服务器地址时，客户端原子清除 `@capacitor/preferences` 中的 Token 与全部 Pinia 状态。

### 5.3 服务端定时备份、清理与恢复冒烟验证（`deploy/backup.sh`, `deploy/verify-restore.sh`）
* 每日 03:00 (UTC+8) 宿主 cron 执行 `deploy/backup.sh`：
  1. `docker exec bk-postgres pg_dump -U $POSTGRES_USER -Fc $POSTGRES_DB | gzip > /backups/bk_$(date +%F).dump.gz`（保留 30 天，生成文件非空校验）；
  2. `docker exec bk-backend python -m app.cli cleanup-expired`（清理过期 `idempotency_keys` 与超过 24h 的 `PREVIEW` 批次，不删除 `COMMITTED`/`ROLLED_BACK` 批次的暂存行）。
* 恢复冒烟脚本 `deploy/verify-restore.sh <backup.dump.gz>`（T006 必做验收项）：
  1. 在 `bk-postgres` 中创建隔离临时库 `bk_restore_verify`（通过 `trap` 确保脚本退出时必定 `DROP DATABASE IF EXISTS bk_restore_verify`）；
  2. `gunzip -c <backup.dump.gz> | docker exec -i bk-postgres pg_restore --exit-on-error --no-owner -U $POSTGRES_USER -d bk_restore_verify`；
  3. 对 `users`、`accounts`、`transactions` 执行 `SELECT COUNT(*)` 校验可读；任意一步失败返回非零退出码。

---

## 6. 分阶段施工计划（Codex Tasks）

| 任务 ID | 范围 | 产出与验证 |
| :--- | :--- | :--- |
| **T001** | 后端底座 + PostgreSQL 16 复合外键 DDL 迁移 + JWT/CORS + 账户/两级分类 + Seed CLI | Alembic 迁移、启动校验、用户 A/B 租户隔离、归档/删除约束 pytest 通过 |
| **T002** | 流水 CRUD + 先锁流水再锁账户事务 + 幂等键表 + 共享 `TransactionScope` 统计与预算引擎 | 并发编辑/删除不漂移、三数严格相等、UTC+8 跨月、负数净支出预算 pytest 通过 |
| **T003** | 微信（`.xlsx`/`.csv`）& 支付宝（`.csv`）隔离解析器 + 资源/超时/并发上限 + 四级归类 + 双边转账记忆 + 两阶段提交/防篡改撤销 | 版本化脱敏夹具 0.00 元误差、同批次退款关联持久化、跨文件部分退款去重、超时/超单元格/超并发限流、`409 BATCH_MUTATED` 通过 |
| **T004** | 前端基础架构 + 登录（含 `serverUrl` 切换清态）+ 移动端快捷记账/流水/资产页面 | 移动端视口验证、表单防重、弱网保留表单、401 跳转验证 |
| **T005** | 电脑网页端月度复盘下钻 + 账单导入预览/双边映射/错误行高亮/批次撤销 + 预算（含归档分类只读/清除）/账户/分类管理 | 端到端联调、ECharts 下钻、预算预警颜色与归档项清除、导入全流程验收 |
| **T006** | Capacitor 安卓工程（debug/release 安全配置）+ Docker Compose 部署、`backup.sh` 与 `verify-restore.sh` 恢复冒烟验证 | `npx cap sync android` + Gradle 构建配置、Compose 启动、备份生成与隔离库 `pg_restore` 恢复冒烟演练通过 |
