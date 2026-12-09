# TECH_SPEC — 架构、数据库 DDL、解析引擎与部署规格 v1.0

## 1. 技术栈选型（成熟开源、零造轮子）

| 层级 | 选型 | 理由 |
| :--- | :--- | :--- |
| 后端框架 | **Python 3.12 + FastAPI + Pydantic v2 + Uvicorn** | 类型清晰、异步/同步灵活、CSV/XLSX 解析生态最强 |
| 数据库与迁移 | **PostgreSQL 16 + SQLAlchemy 2.0 + Alembic** | 严格 `BIGINT`、行锁 `FOR UPDATE`、联合唯一约束、`TIMESTAMPTZ` 原生可靠 |
| 账单解析库 | Python 标准库 `csv` + **`openpyxl`**（`.xlsx`） | 无需自写表格解析器，兼容新版微信 `.xlsx` 与旧版/支付宝 `.csv` |
| 鉴权与加密 | `pwdlib[argon2]`（或 `bcrypt`）+ `PyJWT` (HS256) | 简单无状态 Bearer Token，配合 HTTPS，无冗余 OAuth/RBAC |
| 前端框架 | **Vue 3 + TypeScript + Vite + Pinia + Vue Router** | 单套代码同时输出桌面网页端与安卓端 |
| UI 与图表 | **Tailwind CSS + ECharts** | 轻量可控、无广告无冗余重组件库 |
| 安卓打包 | **Capacitor 6 (`@capacitor/android`, `@capacitor/app`, `@capacitor/status-bar`, `@capacitor/keyboard`, `@capacitor/preferences`)** | 标准 WebView 容器，原生接管返回键、安全区、软键盘、凭证持久化 |
| 部署与备份 | **Docker Compose (PostgreSQL + FastAPI + Nginx)** + 每日 `pg_dump` cron | 单机自有服务器一键起停与全量备份 |

**编码原则（反冗余防御性编程）**：
* 参数格式校验统一由 Pydantic Schema 与数据库约束承担，业务函数内部不重复写无意义的 `if x is None` 兜底。
* 解析器遇到结构破坏（如找不到表头、金额不可解析）直接抛出明确领域异常（`400/422`），严禁静默吞异常或填默认假值。
* 不提前编写 v2 抽象层、插件框架或未使用的字段/接口。

---

## 2. 仓库目录结构

```text
bookkeeping/
├── backend/
│   ├── app/
│   │   ├── main.py                # FastAPI 入口、全局异常处理、CORS
│   │   ├── config.py              # 环境变量配置 (DATABASE_URL, JWT_SECRET, TZ=Asia/Shanghai)
│   │   ├── db.py                  # SQLAlchemy Engine / Session
│   │   ├── models.py              # ORM 模型（与 DDL 1:1 对应）
│   │   ├── schemas/               # Pydantic 请求/响应契约
│   │   ├── routers/               # auth, accounts, categories, transactions, imports, stats, budgets
│   │   ├── services/
│   │   │   ├── ledger.py          # 流水增删改与账户余额原子联动引擎
│   │   │   ├── stats.py           # 唯一统计与预算消耗聚合引擎
│   │   │   ├── categorizer.py     # 四级确定性归类管线
│   │   │   └── import_service.py  # 预览暂存、确认入库、整批撤销事务
│   │   ├── parsers/               # 双平台物理隔离解析器
│   │   │   ├── base.py            # 公共数据结构与清洗纯函数（金额转分、去\t、时间解析）
│   │   │   ├── wechat.py          # 微信 .xlsx / .csv 独立解析器
│   │   │   └── alipay.py          # 支付宝 .csv 独立解析器
│   │   └── cli.py                 # 命令行工具：seed-user / seed-defaults
│   ├── alembic/                   # 数据库迁移脚本
│   ├── tests/                     # pytest 单元与集成测试（含真实结构 CSV/XLSX 夹具）
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── api/                   # axios 实例（鉴权拦截、401 跳转、动态 serverUrl）
│   │   ├── stores/                # auth, accounts, categories
│   │   ├── utils/                 # money.ts (分↔元), time.ts (UTC+8), idempotency.ts
│   │   ├── layouts/               # MobileLayout.vue, DesktopLayout.vue
│   │   ├── pages/                 # Login, Dashboard, Transactions, Record, Imports, Budgets, Accounts, Categories
│   │   └── components/            # CategoryPicker, BudgetBar, TxListItem, etc.
│   ├── capacitor.config.ts
│   ├── android/                   # Capacitor 生成的安卓工程（可本地 Gradle 或 CI 构建 .apk）
│   ├── package.json
│   └── Dockerfile
└── deploy/
    ├── docker-compose.yml         # postgres + backend + nginx(frontend)
    ├── nginx.conf                 # HTTPS 反代 + SPA fallback
    └── backup.sh                  # 每日 pg_dump 全量压缩备份脚本（保留 30 天）
```

---

## 3. 数据库表结构（PostgreSQL 16 DDL）

**全局约定**：
* 所有金额列均为 `BIGINT`（单位：分，1 元 = 100 分），严禁 `FLOAT`/`DOUBLE`/`NUMERIC`。
* 所有时间列为 `TIMESTAMPTZ`；应用连接与所有月度切分固定使用 `Asia/Shanghai`（UTC+8）。
* `accounts`、`categories` 被 `transactions` 引用时采用 `ON DELETE RESTRICT`，数据库层硬保护禁止物理删除。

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
    UNIQUE (user_id, name)
);
CREATE INDEX idx_accounts_user ON accounts(user_id);

-- 3. 两级分类表（parent_id IS NULL 为一级分类，NOT NULL 为二级分类）
-- 约束：正式流水 transactions.category_id 必须指向二级分类（parent_id IS NOT NULL）
CREATE TABLE categories (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    parent_id       BIGINT REFERENCES categories(id) ON DELETE RESTRICT,
    name            VARCHAR(64) NOT NULL,
    flow_type       VARCHAR(16) NOT NULL CHECK (flow_type IN ('EXPENSE', 'INCOME')),
    sort_order      INT NOT NULL DEFAULT 0,
    is_system       BOOLEAN NOT NULL DEFAULT FALSE,
    is_archived     BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, flow_type, parent_id, name)
);
-- PostgreSQL 中 NULL 在 UNIQUE 里互不相等，补充一级分类唯一索引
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
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    committed_at    TIMESTAMPTZ,
    rolled_back_at  TIMESTAMPTZ
);
CREATE INDEX idx_import_batches_user ON import_batches(user_id, created_at DESC);

-- 5. 正式流水表（核心账本）
CREATE TABLE transactions (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tx_type         VARCHAR(16) NOT NULL CHECK (tx_type IN ('EXPENSE', 'INCOME', 'REFUND', 'TRANSFER')),
    amount_cents    BIGINT NOT NULL CHECK (amount_cents > 0),
    account_id      BIGINT NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
    to_account_id   BIGINT REFERENCES accounts(id) ON DELETE RESTRICT,
    category_id     BIGINT REFERENCES categories(id) ON DELETE RESTRICT,
    occurred_at     TIMESTAMPTZ NOT NULL,
    merchant        VARCHAR(128) NOT NULL DEFAULT '',
    note            VARCHAR(255) NOT NULL DEFAULT '',
    source          VARCHAR(16) NOT NULL DEFAULT 'MANUAL' CHECK (source IN ('MANUAL', 'WECHAT', 'ALIPAY')),
    external_tx_id  VARCHAR(128),
    import_batch_id BIGINT REFERENCES import_batches(id) ON DELETE RESTRICT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- 类型与字段完整性硬约束
    CHECK (
        (tx_type = 'TRANSFER' AND to_account_id IS NOT NULL AND to_account_id <> account_id AND category_id IS NULL)
        OR
        (tx_type IN ('EXPENSE', 'INCOME', 'REFUND') AND to_account_id IS NULL AND category_id IS NOT NULL)
    )
);
-- 强幂等唯一约束（仅针对外部导入单号）
CREATE UNIQUE INDEX uq_transactions_external
    ON transactions(user_id, source, external_tx_id)
    WHERE external_tx_id IS NOT NULL;
CREATE INDEX idx_transactions_user_time ON transactions(user_id, occurred_at DESC);
CREATE INDEX idx_transactions_user_cat_time ON transactions(user_id, category_id, occurred_at);
CREATE INDEX idx_transactions_batch ON transactions(import_batch_id) WHERE import_batch_id IS NOT NULL;

-- 6. 导入预览暂存行表（隔离预览数据，绝不污染正式表）
CREATE TABLE import_staging_rows (
    id                  BIGSERIAL PRIMARY KEY,
    batch_id            BIGINT NOT NULL REFERENCES import_batches(id) ON DELETE CASCADE,
    row_index           INT NOT NULL,
    tx_type             VARCHAR(16) NOT NULL CHECK (tx_type IN ('EXPENSE', 'INCOME', 'REFUND', 'TRANSFER')),
    amount_cents        BIGINT NOT NULL CHECK (amount_cents > 0),
    occurred_at         TIMESTAMPTZ NOT NULL,
    merchant            VARCHAR(128) NOT NULL DEFAULT '',
    item_desc           VARCHAR(255) NOT NULL DEFAULT '',
    raw_pay_method      VARCHAR(128) NOT NULL DEFAULT '',
    raw_platform_cat    VARCHAR(64) NOT NULL DEFAULT '',
    external_tx_id      VARCHAR(128) NOT NULL,
    parent_external_id  VARCHAR(128),                -- 退款尝试回溯的原订单号
    suggested_account_id    BIGINT REFERENCES accounts(id) ON DELETE SET NULL,
    suggested_to_account_id BIGINT REFERENCES accounts(id) ON DELETE SET NULL,
    suggested_category_id   BIGINT REFERENCES categories(id) ON DELETE SET NULL,
    match_source        VARCHAR(24) NOT NULL CHECK (match_source IN ('MERCHANT_RULE', 'KEYWORD_RULE', 'PLATFORM_MAP', 'REFUND_TRACE', 'UNCONFIRMED', 'TRANSFER')),
    is_duplicate        BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX idx_staging_batch ON import_staging_rows(batch_id, row_index);

-- 7. 商户精确记忆规则表（归类优先级 1）
CREATE TABLE merchant_rules (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    merchant_norm   VARCHAR(128) NOT NULL,           -- 清洗小写去空格后的精确商户名
    flow_type       VARCHAR(16) NOT NULL CHECK (flow_type IN ('EXPENSE', 'INCOME')),
    category_id     BIGINT NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, merchant_norm, flow_type)
);

-- 8. 关键词/正则规则表（归类优先级 2，带权重）
CREATE TABLE keyword_rules (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    pattern         VARCHAR(128) NOT NULL,
    is_regex        BOOLEAN NOT NULL DEFAULT FALSE,
    priority        INT NOT NULL DEFAULT 100,        -- 数值越大优先级越高（如“美团买药”=200 > “美团”=100）
    flow_type       VARCHAR(16) NOT NULL CHECK (flow_type IN ('EXPENSE', 'INCOME')),
    category_id     BIGINT NOT NULL REFERENCES categories(id) ON DELETE RESTRICT
);
CREATE INDEX idx_keyword_rules_user ON keyword_rules(user_id, flow_type, priority DESC);

-- 9. 支付方式 -> 系统账户映射记忆表
CREATE TABLE payment_account_mappings (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    source          VARCHAR(16) NOT NULL CHECK (source IN ('WECHAT', 'ALIPAY')),
    raw_pay_method  VARCHAR(128) NOT NULL,
    account_id      BIGINT NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, source, raw_pay_method)
);

-- 10. 月度预算表（category_id IS NULL 代表月度总预算；NOT NULL 代表一级分类预算）
CREATE TABLE budgets (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    year_month      CHAR(7) NOT NULL CHECK (year_month ~ '^\d{4}-(0[1-9]|1[0-2])$'),
    category_id     BIGINT REFERENCES categories(id) ON DELETE RESTRICT,
    amount_cents    BIGINT NOT NULL CHECK (amount_cents > 0),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX uq_budgets_total ON budgets(user_id, year_month) WHERE category_id IS NULL;
CREATE UNIQUE INDEX uq_budgets_category ON budgets(user_id, year_month, category_id) WHERE category_id IS NOT NULL;

-- 11. 写接口幂等键表（防弱网连点重复记账）
CREATE TABLE idempotency_keys (
    user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    idem_key        VARCHAR(64) NOT NULL,
    tx_id           BIGINT NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, idem_key)
);
```

---

## 4. 核心引擎设计

### 4.1 账户余额原子联动引擎（`services/ledger.py`）
* **余额影响函数** `balance_deltas(tx) -> dict[account_id, delta_cents]`：
  * `EXPENSE`: `{account_id: -amount_cents}`
  * `INCOME`: `{account_id: +amount_cents}`
  * `REFUND`: `{account_id: +amount_cents}`
  * `TRANSFER`: `{account_id: -amount_cents, to_account_id: +amount_cents}`
* **行锁顺序防死锁**：在单个数据库事务内，先收集所有受影响的 `account_id` 去重并按 **升序排列**，执行 `SELECT id, current_balance FROM accounts WHERE user_id = :uid AND id = ANY(:ids) ORDER BY id FOR UPDATE`，再统一累加增量。
* **修改流水**：`net_delta = balance_deltas(new_tx) - balance_deltas(old_tx)`，先反向冲销旧影响、再叠加新影响，全部在同一事务内提交。
* **删除流水 / 整批撤销**：对每条待删流水取 `-balance_deltas(tx)` 聚合到各账户，先删除 `transactions`，再更新 `accounts.current_balance` 与 `import_batches.status = 'ROLLED_BACK'`，全在同一事务内完成。
* **防弱网连点**：`POST /api/v1/transactions` 接受可选 Header `Idempotency-Key`；事务内先查 `idempotency_keys`，命中则直接返回原 `tx_id` 对应记录（HTTP 200），未命中则写入流水并插入 `idempotency_keys`。

### 4.2 微信 & 支付宝双平台物理隔离解析器（`parsers/`）
参考 `ezBookkeeping` 的国内账单解析实践，微信与支付宝物理拆分为两个独立模块：

1. **通用预处理（`parsers/base.py`）**：
   * CSV 解码：依次尝试 `utf-8-sig` $\rightarrow$ `gb18030`，均失败则报 `400 文件编码不支持`。
   * 字符串清洗：`strip()` + 去除末尾/首部 `\t` 与不可见空格。
   * 金额转分：去除 `¥`/`￥`/`,`/空格，用 `Decimal(s)` 精确乘 `100` 转 `int`（禁止 `float`）。
   * 时间解析：解析 `YYYY-MM-DD HH:MM:SS` 或 `YYYY/M/D H:MM`，强制附加 `ZoneInfo("Asia/Shanghai")`。
2. **微信解析器（`parsers/wechat.py`）**：
   * 支持 `.xlsx`（`openpyxl.load_workbook(..., read_only=True, data_only=True)`）与 `.csv`。
   * **动态表头锚定**：扫描前 50 行，找到同时包含 `交易时间`、`交易类型`、`交易对方`、`收/支`、`金额(元)`（兼容 `金额`）的行作为表头；找不到直接报 `400 未识别到微信账单表头`。
   * **状态过滤**：`当前状态` 命中 `交易关闭 / 支付失败 / 等待付款 / 已撤销 / 对方已退还(非有效)` 时剔除并计入 `invalid_rows`。
   * **判定顺序**：
     1. **优先退款**：`交易类型` 含 `退款` 或 `当前状态` 含 `已全额退款/已部分退款/退款成功` 且该行为退款入账行（通常微信标为 `收/支 == 收入` 或 `/` 且 `交易类型` 含 `退款`）$\rightarrow$ `REFUND`。注意：原始消费行即使状态显示“已全额退款”，其本身仍是 `EXPENSE`（退款另有一条退款行抵消，二者叠加净支出 = 0，切勿把原消费行也删掉导致多扣！）。
     2. **内部划转**：`收/支 == '/'` 或 `中性交易`，或 `交易类型` 命中 `零钱提现 / 零钱充值 / 转入零钱通 / 零钱通转出 / 信用卡还款` $\rightarrow$ `TRANSFER`。
     3. 其余：`收/支 == '支出'` $\rightarrow$ `EXPENSE`；`收/支 == '收入'` $\rightarrow$ `INCOME`。
3. **支付宝解析器（`parsers/alipay.py`）**：
   * 支持 `.csv`。
   * **动态表头锚定**：扫描前 50 行，找到同时包含 `交易时间`、`交易分类`、`交易对方`、`收/支`、`金额`、`交易状态` 的行；丢弃顶部汇总与尾部注释行（如 `---` 分隔后的说明）。
   * **状态过滤**：`交易状态` 命中 `交易关闭 / 等待付款 / 支付失败 / 已撤销` 剔除。
   * **判定顺序**：
     1. **优先退款**：`交易状态` 为 `退款成功` 或 `商品说明` 以 `退款-` 开头（即使支付宝标为 `不计收支`）$\rightarrow$ `REFUND`。
     2. **内部划转**：`收/支 == '不计收支'` 且非退款（如余额宝转入/转出、提现、花呗/信用卡还款、理财转入转出）$\rightarrow$ `TRANSFER`。
     3. 其余：`收/支 == '支出'` $\rightarrow$ `EXPENSE`；`收/支 == '收入'` $\rightarrow$ `INCOME`。
4. **防部分退款冲突的 `external_tx_id` 构造规则**：
   * 非退款行：`base_id = clean(交易单号)`。
   * 退款行：`base_id = f"{clean(交易单号)}:REFUND:{occurred_at_epoch}:{amount_cents}"`，同时将 `clean(交易单号)` 存入 `parent_external_id` 用于回溯原消费分类。
   * 若同一份文件内仍出现完全相同的 `base_id`（极罕见同秒同金额两笔部分退款），按出现序号追加 `:{seq}`（从 2 开始），保证同一文件重复上传时键值 100% 确定且可幂等去重。

### 4.3 四级确定性归类管线（`services/categorizer.py`）
对 `EXPENSE` / `INCOME` / `REFUND` 按严格优先级执行（`TRANSFER` 直接跳过，标记 `match_source = 'TRANSFER'`）：
0. **退款原单回溯（仅 `REFUND`）**：先用 `parent_external_id` 在 `transactions` 与同批次 `EXPENSE` 行中查找原分类；未找到再按相同 `merchant_norm` 查找最近一笔 `EXPENSE` 分类；命中则 `match_source = 'REFUND_TRACE'`。
1. **商户精确记忆库**：查 `merchant_rules(user_id, merchant_norm, flow_type)`（退款按 `EXPENSE` 类查）$\rightarrow$ `MERCHANT_RULE`。
2. **关键词/正则规则库**：按 `priority DESC` 遍历 `keyword_rules`，匹配 `merchant + " " + item_desc`（内置默认规则如 `美团买药(200) > 美团(100)`、`滴滴/高德打车`、`星巴克/瑞幸`、`盒马/山姆/超市`、`水电燃气/话费` 等）$\rightarrow$ `KEYWORD_RULE`。
3. **平台原生分类映射**：静态映射表将支付宝 `交易分类`（如 `餐饮美食`、`交通出行`、`日用百货`、`医疗健康` 等）或微信明确交易类型映射到内置默认二级分类 $\rightarrow$ `PLATFORM_MAP`。
4. **兜底待确认**：若 `merchant` 与 `item_desc` 为个人扫码/转账且无有效商品说明，或前三步均未命中 $\rightarrow$ `suggested_category_id = NULL`，`match_source = 'UNCONFIRMED'`，预览页强制置顶。

### 4.4 统一后端统计与预算引擎（`services/stats.py`）
* **月度时间边界（严格东八区左闭右开）**：
  ```python
  tz = ZoneInfo("Asia/Shanghai")
  start = datetime(year, month, 1, 0, 0, 0, tzinfo=tz)
  end = datetime(year + (month // 12), (month % 12) + 1, 1, 0, 0, 0, tzinfo=tz)
  # SQL 条件: occurred_at >= :start AND occurred_at < :end
  ```
* **单一聚合公式**：
  * `gross_expense_cents = SUM(amount_cents) FILTER (WHERE tx_type = 'EXPENSE')`
  * `refund_cents = SUM(amount_cents) FILTER (WHERE tx_type = 'REFUND')`
  * `net_expense_cents = gross_expense_cents - refund_cents`（可为负，后端直接返回精确整数）
  * `income_cents = SUM(amount_cents) FILTER (WHERE tx_type = 'INCOME')`
  * `balance_cents = income_cents - net_expense_cents`
  * 按一级分类分组时：`JOIN categories c2 ON t.category_id = c2.id JOIN categories c1 ON c2.parent_id = c1.id`，对每个 `c1.id` 计算同样的 `net_expense_cents`，保证所有一级分类 `net_expense_cents` 之和与月度总 `net_expense_cents` **严格相等（0 分误差）**。
* **预算消耗**：直接复用同一聚合结果：`spent_cents = net_expense_cents`；`usage_ratio = 0.0 if spent_cents <= 0 else round(spent_cents / budget_cents, 4)`；`status = 'OVER' if spent_cents >= budget_cents else ('WARNING' if spent_cents * 10 >= budget_cents * 8 else 'NORMAL')`（整数比较避免浮点边界误差，如 `80%` 用 `spent * 100 >= budget * 80`）。

---

## 5. 安卓端 Capacitor 与服务端部署规格
* **Capacitor 配置**：
  * `android/app/src/main/res/xml/network_security_config.xml`：生产强制 HTTPS；仅 debug 构建允许 cleartext 连本地调试服务。
  * 启动时配置 `StatusBar.setOverlaysWebView({ overlay: false })` 或配合 `viewport-fit=cover` + CSS `env(safe-area-inset-*)`；`Keyboard` 插件设为 `resize: 'body'`。
  * Token 与 `serverUrl` 使用 `@capacitor/preferences` 持久化（Web 端自动降级为 `localStorage`），杀进程重开自动恢复登录态。
  * 监听 `App.addListener('backButton', ...)` 实现二级页返回、首页双击退出。
* **服务端定时备份（`deploy/backup.sh`）**：
  * 每日 03:00 (UTC+8) 通过宿主 cron 执行 `docker exec bk-postgres pg_dump -U $POSTGRES_USER -Fc $POSTGRES_DB | gzip > /backups/bk_$(date +%F).dump.gz`，自动清理 30 天前旧备份。

---

## 6. 分阶段施工计划（Codex Tasks）

| 任务 ID | 范围 | 产出与验证 |
| :--- | :--- | :--- |
| **T001** | 后端底座 + DDL 迁移 + 鉴权 + 账户/两级分类 + Seed CLI | Alembic 迁移、默认分类与关键词规则初始化、pytest 基础测试通过 |
| **T002** | 流水 CRUD + 余额原子联动 + 幂等键 + 统一统计与预算引擎 | 全套余额守恒、跨月 UTC+8 边界、负数/零预算、防连点集成测试通过 |
| **T003** | 微信（`.xlsx`/`.csv`）& 支付宝（`.csv`）解析器 + 四级归类 + 预览/入库/整批撤销 | 真实结构测试集 0.00 元误差、部分退款去重、整批撤销回退余额测试通过 |
| **T004** | 前端基础架构 + 登录 + 移动端快捷记账/流水/资产页面 | 移动端视口验证、表单防重、弱网保留表单验证 |
| **T005** | 电脑网页端月度复盘图表下钻 + 账单导入预览/映射/批次撤销 + 预算/账户/分类管理 | 端到端联调、ECharts 下钻、预算预警颜色与导入全流程验收 |
| **T006** | Capacitor 安卓工程封装 + Docker Compose 部署与每日备份脚本 | `npx cap sync android` + Gradle 构建配置、Compose 启动与 `backup.sh` 演练 |
