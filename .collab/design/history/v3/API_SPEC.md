# API_SPEC — RESTful API 接口契约 v2.0

## 1. 全局约定与错误码注册表
* **Base Path**：`/api/v1`
* **编码与格式**：JSON (`Content-Type: application/json`)；文件上传 `multipart/form-data`。
* **鉴权**：除 `POST /api/v1/auth/login` 与 `GET /api/v1/health` 外，全部需 `Authorization: Bearer <token>`。
* **金额与时间**：所有金额字段以 `_cents` 结尾（JSON `integer`，单位：分）；所有时间为东八区 ISO-8601（如 `"2026-03-31T23:59:59+08:00"`）。
* **统一错误信封（所有非 2xx 响应均严格包含 3 个字段，`detail` 不可省略）**：
  ```json
  { "code": "ERROR_CODE", "message": "人类可读中文错误说明", "detail": null }
  ```

### 1.1 稳定业务错误码注册表（前端状态机仅依赖 `code`）

| HTTP | `code` | 触发场景 | `detail` 结构 |
| :--- | :--- | :--- | :--- |
| `400` | `UNSUPPORTED_ENCODING` | CSV 无法以 UTF-8-SIG 或 GB18030 解码 | `null` |
| `400` | `MISSING_REQUIRED_COLUMNS` | 账单缺少必需列或未找到表头 | `{ "missing_columns": ["交易单号"] }` |
| `400` | `INVALID_AMOUNT_PRECISION` | 账单金额超过两位小数或无法解析 | `{ "row_index": 12, "raw_value": "1.239" }` |
| `400` | `CATEGORY_FLOW_MISMATCH` | 分类方向与流水类型不兼容 | `{ "tx_type": "EXPENSE", "category_id": 21 }` |
| `401` | `INVALID_CREDENTIALS` | 用户名或密码错误 | `null` |
| `401` | `TOKEN_EXPIRED` | JWT 已过期 | `null` |
| `401` | `INVALID_TOKEN` | JWT 缺失或签名无效 | `null` |
| `404` | `NOT_FOUND` | 资源不存在或不属于当前用户 | `{ "resource": "transaction", "id": 99 }` |
| `404` | `PREVIOUS_MONTH_NO_BUDGET` | 上月无任何预算可沿用 | `{ "previous_month": "2026-03" }` |
| `409` | `DUPLICATE_RESOURCE` | 账户名或同级分类名重复 | `{ "field": "name" }` |
| `409` | `ACCOUNT_IN_USE` | 账户已关联历史流水，禁止物理删除 | `{ "transaction_count": 12 }` |
| `409` | `CATEGORY_IN_USE` | 分类已关联历史流水，禁止物理删除 | `{ "transaction_count": 5 }` |
| `409` | `CATEGORY_HAS_CHILDREN` | 一级分类下仍有二级分类，禁止直接删除 | `{ "child_count": 3 }` |
| `409` | `RESOURCE_ARCHIVED` | 新写入引用了已停用账户或分类 | `{ "resource": "account", "id": 3 }` |
| `409` | `IDEMPOTENCY_KEY_REUSED` | 相同 `Idempotency-Key` 携带不同请求体 | `null` |
| `409` | `BATCH_ALREADY_COMMITTED` | 批次已提交且未使用原幂等键 | `{ "batch_id": 8, "status": "COMMITTED" }` |
| `409` | `BATCH_ALREADY_ROLLED_BACK` | 批次已撤销且未使用原幂等键 | `{ "batch_id": 8, "status": "ROLLED_BACK" }` |
| `409` | `BATCH_MUTATED` | 批次入库后有流水被手动修改或删除，拒绝整批撤销 | `{ "expected_rows": 136, "actual_rows": 135, "mutated_transaction_ids": [501] }` |
| `408` | `PARSE_TIMEOUT` | 账单解析超过 15 秒截止时间 | `{ "timeout_seconds": 15 }` |
| `410` | `PREVIEW_EXPIRED` | 预览批次已超过 24 小时 TTL | `{ "batch_id": 8, "expired_at": "..." }` |
| `413` | `FILE_TOO_LARGE` | 上传文件超过 10 MB | `{ "max_bytes": 10485760 }` |
| `422` | `TOO_MANY_ROWS` | 账单行数超过 10,000 行上限 | `{ "max_rows": 10000 }` |
| `422` | `TOO_MANY_CELLS` | 账单单元格总数超过 300,000 上限 | `{ "max_cells": 300000 }` |
| `429` | `TOO_MANY_CONCURRENT_IMPORTS` | 当前用户同时进行中的预览解析超过 2 个 | `{ "max_concurrent": 2 }` |
| `422` | `IMPORT_VALIDATION_FAILED` | 导入 commit 服务端逐行校验失败 | `[{ "staging_id": 1001, "field": "to_account_id", "code": "REQUIRED", "message": "转账必须指定转入账户" }]` |
| `422` | `VALIDATION_ERROR` | 常规 Pydantic 参数校验失败 | `[{ "field": "amount_cents", "message": "..." }]` |

---

## 2. 鉴权与健康检查

### `GET /api/v1/health`
* 返回：`200 { "status": "ok", "timezone": "Asia/Shanghai" }`

### `POST /api/v1/auth/login`
* 请求：`{ "username": "admin", "password": "secret" }`
* 返回：
  ```json
  {
    "access_token": "...",
    "token_type": "bearer",
    "expires_in": 2592000,
    "expires_at": "2027-01-07T15:00:00+08:00",
    "user": { "id": 1, "username": "admin" }
  }
  ```
* 失败：`401 { "code": "INVALID_CREDENTIALS", "message": "用户名或密码错误", "detail": null }`

### `GET /api/v1/auth/me`
* 返回：`200 { "id": 1, "username": "admin" }`

---

## 3. 账户管理（`/accounts`）

### `GET /api/v1/accounts`
* Query：`include_archived=false`（默认 `false`）
* 说明：`total_balance_cents` **始终包含用户全部账户（含已停用）**，避免停用有余额账户导致总资产凭空消失；同时返回 `active_balance_cents` 表示启用账户之和。
* 返回：
  ```json
  {
    "total_balance_cents": 1250000,
    "active_balance_cents": 1200000,
    "items": [
      {
        "id": 1,
        "name": "微信零钱",
        "account_type": "WECHAT",
        "initial_balance_cents": 100000,
        "current_balance_cents": 85000,
        "is_archived": false,
        "has_transactions": true
      }
    ]
  }
  ```

### `POST /api/v1/accounts`
* 请求：`{ "name": "招行储蓄卡", "account_type": "DEBIT_CARD", "initial_balance_cents": 500000 }`
* 行为：创建时 `current_balance_cents = initial_balance_cents`，返回 `201`。

### `PATCH /api/v1/accounts/{id}`
* 请求：`{ "name": "招行工资卡", "account_type": "DEBIT_CARD", "is_archived": false }`（不支持直接改余额）。

### `DELETE /api/v1/accounts/{id}`
* 行为：若存在任意关联 `transactions`，返回 `409 ACCOUNT_IN_USE`；否则删除账户（同时级联清理该账户的未使用映射规则）返回 `204`。

---

## 4. 两级分类管理（`/categories`）

### `GET /api/v1/categories`
* Query：`flow_type=EXPENSE|INCOME`（可选），`include_archived=false`
* 返回树形结构（包含 `level: 1|2`、`is_archived`、`has_transactions`）。

### `POST /api/v1/categories`
* 请求：`{ "parent_id": 10, "name": "咖啡饮品", "flow_type": "EXPENSE", "sort_order": 0 }`
* 规则：`parent_id == null` 创建 `level=1`；非空创建 `level=2`（父分类必须属于当前用户、`level=1`、`flow_type` 一致且未归档）。

### `PATCH /api/v1/categories/{id}`
* 请求：`{ "name": "咖啡茶饮", "sort_order": 1, "is_archived": false }`

### `DELETE /api/v1/categories/{id}`
* 行为：
  * 若为 L1 且存在 L2 子分类，返回 `409 CATEGORY_HAS_CHILDREN`；
  * 若已关联 `transactions`，返回 `409 CATEGORY_IN_USE`；
  * 否则删除（级联清理无流水分类关联的规则/预算）返回 `204`。

---

## 5. 流水管理（`/transactions`）

### `GET /api/v1/transactions`
* Query（全部由共享 `TransactionScope` 解析）：
  * `month=YYYY-MM`、`tx_type`、`category_l1_id`、`category_id`、`account_id`（匹配转出或转入）、`keyword`、`import_batch_id`、`page=1`、`page_size=50`
* 返回：
  ```json
  {
    "total": 120,
    "scope_net_expense_cents": 356800,
    "scope_income_cents": 1200000,
    "items": [
      {
        "id": 501,
        "tx_type": "EXPENSE",
        "amount_cents": 3500,
        "account_id": 1,
        "account_name": "微信零钱",
        "account_is_archived": false,
        "to_account_id": null,
        "to_account_name": null,
        "category_id": 11,
        "category_name": "外卖",
        "category_is_archived": false,
        "category_l1_id": 10,
        "category_l1_name": "餐饮美食",
        "occurred_at": "2026-03-15T12:30:00+08:00",
        "merchant": "美团外卖",
        "note": "午餐",
        "source": "MANUAL",
        "import_batch_id": null,
        "refund_of_transaction_id": null
      }
    ]
  }
  ```
  注：`scope_net_expense_cents` 与 `scope_income_cents` 为**分页前全筛选范围**聚合，不排除归档分类。

### `POST /api/v1/transactions`
* Header：`Idempotency-Key: <uuid>`（客户端保存按钮必传）
* 请求：`{ "tx_type", "amount_cents", "account_id", "to_account_id", "category_id", "occurred_at", "merchant", "note" }`
* 校验：全部引用属于当前用户且未归档；符合类型与二级分类约束；幂等键同 payload 返回原响应，不同 payload 返回 `409 IDEMPOTENCY_KEY_REUSED`。

### `PUT /api/v1/transactions/{id}`
* 行为：先 `FOR UPDATE` 锁该流水行 $\rightarrow$ 校验归属与归档规则（允许保持原归档对象不变，禁止新指向其他归档对象）$\rightarrow$ 按 `account_id ASC` 锁所有受影响账户 $\rightarrow$ 更新流水与余额。

### `DELETE /api/v1/transactions/{id}`
* 行为：先 `FOR UPDATE` 锁该流水行 $\rightarrow$ 按 `account_id ASC` 锁受影响账户 $\rightarrow$ 删除并反向冲销余额，返回 `204`。

### `POST /api/v1/transactions/batch-category`
* 请求：`{ "transaction_ids": [501, 502], "category_id": 12 }`
* 校验：目标分类属于当前用户、未归档、`level=2`；全部目标流水属于当前用户、非 `TRANSFER`、且方向与分类 `flow_type` 一致（否则整批报 `400/404/409`）。
* 返回：`200 { "updated_count": 2 }`

---

## 6. 账单导入与批次撤销（`/imports`）

### `POST /api/v1/imports/preview`
* `multipart/form-data`：`source` (`WECHAT` | `ALIPAY`) + `file`（`<= 10 MB`，`<= 10,000` 行）
* 返回：
  ```json
  {
    "batch_id": 8,
    "source": "WECHAT",
    "filename": "微信支付账单.xlsx",
    "expires_at": "2026-12-09T15:00:00+08:00",
    "summary": {
      "total_rows": 150,
      "invalid_rows": 6,
      "duplicate_rows_hint": 4,
      "valid_rows": 140,
      "expense_cents": 452300,
      "income_cents": 120000,
      "refund_cents": 18500,
      "transfer_count": 12,
      "unconfirmed_count": 7,
      "collision_count": 0
    },
    "unmapped_pay_methods": ["零钱通", "招商银行储蓄卡(1234)"],
    "rows": [
      {
        "staging_id": 1001,
        "row_index": 1,
        "tx_type": "EXPENSE",
        "amount_cents": 2800,
        "occurred_at": "2026-03-10T18:20:00+08:00",
        "merchant": "美团买药",
        "item_desc": "感冒灵",
        "raw_tx_kind": "商户消费",
        "raw_pay_method": "零钱",
        "suggested_account_id": 1,
        "suggested_to_account_id": null,
        "suggested_category_id": 45,
        "match_source": "KEYWORD_RULE",
        "is_duplicate": false,
        "is_hash_id": false,
        "id_collision": false
      }
    ]
  }
  ```

### `DELETE /api/v1/imports/{batch_id}`
* 放弃未提交的 `PREVIEW` 批次（校验归属且状态为 `PREVIEW`，级联删除 staging rows），返回 `204`。

### `POST /api/v1/imports/{batch_id}/commit`
* Header：`Idempotency-Key: <uuid>`（必传，重放返回首次 200 结果）
* 请求（`rows` 必须覆盖该批次全部非重复 staging rows，缺失/重复/跨批次 ID 均报 `422 IMPORT_VALIDATION_FAILED`）：
  ```json
  {
    "pay_method_mappings": [
      { "raw_pay_method": "零钱通", "account_id": 2, "remember": true }
    ],
    "rows": [
      {
        "staging_id": 1001,
        "include": true,
        "account_id": 1,
        "to_account_id": null,
        "category_id": 45,
        "note": "感冒灵",
        "remember_merchant": true,
        "remember_transfer": false
      }
    ]
  }
  ```
* 行为（单事务）：
  1. `FOR UPDATE` 锁 batch，校验归属；若已过 `expires_at` 报 `410 PREVIEW_EXPIRED`；若非 `PREVIEW`（且非同幂等键重放）报 `409 BATCH_ALREADY_COMMITTED` / `BATCH_ALREADY_ROLLED_BACK`。
  2. 权威逐行校验所有 `include=true` 行的账户、分类归属、未归档、类型匹配、转账双边不同；任意失败整批回滚返回 `422 IMPORT_VALIDATION_FAILED`（附逐行 `detail`）。
  3. Upsert 勾选记住的 `payment_account_mappings`、`transfer_account_mappings`、`merchant_rules`。
  4. 两阶段插入 `transactions`（`ON CONFLICT (user_id, source, external_tx_id) WHERE external_tx_id IS NOT NULL DO NOTHING RETURNING id`）：Pass 1 先插全部非 `REFUND` 行并记录 `staging_id -> tx_id`；Pass 2 再插 `REFUND` 行，优先按 `suggested_refund_of_staging_id`（Pass 1 映射）$\rightarrow$ `suggested_refund_of_id` $\rightarrow$ `parent_external_tx_id` 解析并写入 `refund_of_transaction_id`，同时写入 `import_staging_id` 与 `import_fingerprint`；仅对实际插入成功行按 `account_id ASC` 锁账户更新余额。
  5. 更新批次为 `COMMITTED` 并写幂等快照。
* 返回：`200 { "batch_id": 8, "status": "COMMITTED", "imported_rows": 136, "skipped_rows": 4 }`

### `GET /api/v1/imports/batches`
* 返回历史 `COMMITTED` 与 `ROLLED_BACK` 批次列表（按 `created_at DESC`）。

### `POST /api/v1/imports/{batch_id}/rollback`
* Header：`Idempotency-Key: <uuid>`（可选，重放返回首次结果）
* 行为（单事务）：锁 batch $\rightarrow$ 按 `id ASC` 锁成员 `transactions` $\rightarrow$ 校验成员数与 `import_fingerprint`（不符则报 `409 BATCH_MUTATED`）$\rightarrow$ 按 `account_id ASC` 锁账户并反向冲销余额 $\rightarrow$ 删除流水并置批次 `ROLLED_BACK`。
* 返回：`200 { "batch_id": 8, "status": "ROLLED_BACK", "deleted_rows": 136 }`

---

## 7. 统一统计报表与预算（`/stats`, `/budgets`）

### `GET /api/v1/stats/monthly`
* Query：`month=YYYY-MM`（必填）
* 返回（包含有流水的归档一级分类，保证 `SUM(categories[].net_expense_cents) == net_expense_cents`）：
  ```json
  {
    "month": "2026-03",
    "gross_expense_cents": 500000,
    "refund_cents": 20000,
    "net_expense_cents": 480000,
    "income_cents": 1500000,
    "balance_cents": 1020000,
    "categories": [
      {
        "category_l1_id": 10,
        "category_l1_name": "餐饮美食",
        "is_archived": false,
        "gross_expense_cents": 160000,
        "refund_cents": 5000,
        "net_expense_cents": 155000
      }
    ]
  }
  ```

### `GET /api/v1/stats/trend`
* Query：`months=6|12`（默认 `6`），`end_month=YYYY-MM`（默认当前东八区月）

### `GET /api/v1/budgets`
* Query：`month=YYYY-MM`
* 说明：返回总预算 + 全部启用支出一级分类（及当月有消耗或有预算的归档支出一级分类）。未设预算时 `budget_cents/remaining_cents/usage_percent` 为 `null`，`status = "UNSET"`；净支出为负时 `remaining_cents = budget_cents - spent_cents`、`usage_percent = 0.0`、`status = "NORMAL"`。

### `PUT /api/v1/budgets`
* 请求：`{ "month": "2026-03", "category_l1_id": null, "amount_cents": 600000 }`
* 说明：`amount_cents: null` 原子删除该预算项（允许清除已归档一级分类的旧预算），返回删除后的 `UNSET` 预算对象；非空时校验目标分类为当前用户未归档的支出一级分类并 upsert（归档分类新建/修改金额返回 `409 RESOURCE_ARCHIVED`）。

### `POST /api/v1/budgets/copy-previous`
* 请求：`{ "month": "2026-04" }`
* 语义：固定 `REPLACE`（全量用上月预算替换目标月预算，仅复制未归档分类预算与总预算；若上月无任何预算返回 `404 PREVIOUS_MONTH_NO_BUDGET`）。
* 返回：`200` 同 `GET /api/v1/budgets?month=2026-04` 结构。
