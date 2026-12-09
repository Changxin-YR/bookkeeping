# API_SPEC — RESTful API 接口契约 v1.0

## 1. 全局约定
* **Base Path**：`/api/v1`
* **编码与格式**：JSON (`Content-Type: application/json`)；文件上传使用 `multipart/form-data`。
* **鉴权**：除 `POST /api/v1/auth/login` 与 `GET /api/v1/health` 外，所有接口必须在 Header 携带 `Authorization: Bearer <token>`；未携带或失效返回 `401`。
* **金额与时间**：
  * 所有金额字段以 `_cents` 结尾，类型为 JSON 整数（`integer`，单位：分）。
  * 所有时间字段为带东八区偏移的 ISO-8601 字符串，例如 `"2026-03-31T23:59:59+08:00"`。
* **统一错误格式**：
  ```json
  { "code": "ERROR_CODE", "message": "人类可读中文错误说明", "detail": null }
  ```
  常用状态码：`400` 业务/解析错误，`401` 未登录/过期，`404` 资源不存在，`409` 唯一冲突或存在历史流水禁止物理删除，`422` 参数校验失败。

---

## 2. 鉴权与健康检查

### `GET /api/v1/health`
* 返回：`200 { "status": "ok", "timezone": "Asia/Shanghai" }`

### `POST /api/v1/auth/login`
* 请求：`{ "username": "admin", "password": "secret" }`
* 返回：`200 { "access_token": "...", "token_type": "bearer", "user": { "id": 1, "username": "admin" } }`
* 失败：`401 { "code": "INVALID_CREDENTIALS", "message": "用户名或密码错误" }`

### `GET /api/v1/auth/me`
* 返回：`200 { "id": 1, "username": "admin" }`

---

## 3. 账户管理（`/accounts`）

### `GET /api/v1/accounts`
* Query：`include_archived=false`（默认 `false`）
* 返回：
  ```json
  {
    "total_balance_cents": 1250000,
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
* 行为：创建时 `current_balance_cents = initial_balance_cents`。返回 `201` 账户对象。

### `PATCH /api/v1/accounts/{id}`
* 请求：`{ "name": "招行工资卡", "account_type": "DEBIT_CARD", "is_archived": false }`（不支持直接修改 `current_balance_cents`，余额只能通过流水变更）。

### `DELETE /api/v1/accounts/{id}`
* 行为：若该账户存在任意历史流水（作为 `account_id` 或 `to_account_id`），返回 `409 { "code": "ACCOUNT_IN_USE", "message": "该账户已关联历史流水，禁止删除，请使用停用功能" }`；否则物理删除返回 `204`。

---

## 4. 两级分类管理（`/categories`）

### `GET /api/v1/categories`
* Query：`flow_type=EXPENSE|INCOME`（可选），`include_archived=false`
* 返回树形结构：
  ```json
  {
    "items": [
      {
        "id": 10,
        "name": "餐饮美食",
        "flow_type": "EXPENSE",
        "is_archived": false,
        "children": [
          { "id": 11, "parent_id": 10, "name": "外卖", "flow_type": "EXPENSE", "is_archived": false, "has_transactions": true }
        ]
      }
    ]
  }
  ```

### `POST /api/v1/categories`
* 请求：`{ "parent_id": 10, "name": "咖啡饮品", "flow_type": "EXPENSE", "sort_order": 0 }`（`parent_id` 为 `null` 时创建一级分类；非空时校验父分类为一级分类且 `flow_type` 一致）。

### `PATCH /api/v1/categories/{id}`
* 请求：`{ "name": "咖啡茶饮", "sort_order": 1, "is_archived": false }`

### `DELETE /api/v1/categories/{id}`
* 行为：若该分类（或其子分类）已关联流水，返回 `409 { "code": "CATEGORY_IN_USE", "message": "该分类已关联历史流水，禁止删除，请使用停用功能" }`；否则删除返回 `204`。

---

## 5. 流水管理（`/transactions`）

### `GET /api/v1/transactions`
* Query：
  * `month=YYYY-MM`（可选，按 UTC+8 左闭右开切分）
  * `tx_type=EXPENSE|INCOME|REFUND|TRANSFER`（可选）
  * `category_l1_id`（可选，匹配该一级分类下全部二级分类，供饼图下钻使用）
  * `category_id`（可选，精确二级分类）
  * `account_id`（可选，匹配 `account_id` 或 `to_account_id`）
  * `keyword`（可选，模糊匹配 `merchant` 或 `note`）
  * `import_batch_id`（可选）
  * `page=1&page_size=50`
* 返回：
  ```json
  {
    "total": 120,
    "net_expense_cents": 356800,
    "income_cents": 1200000,
    "items": [
      {
        "id": 501,
        "tx_type": "EXPENSE",
        "amount_cents": 3500,
        "account_id": 1,
        "account_name": "微信零钱",
        "to_account_id": null,
        "to_account_name": null,
        "category_id": 11,
        "category_name": "外卖",
        "category_l1_id": 10,
        "category_l1_name": "餐饮美食",
        "occurred_at": "2026-03-15T12:30:00+08:00",
        "merchant": "美团外卖",
        "note": "午餐",
        "source": "MANUAL",
        "import_batch_id": null
      }
    ]
  }
  ```
  注：响应中 `net_expense_cents` 与 `income_cents` 由统一统计引擎按相同筛选条件计算，保证与报表严格一致。

### `POST /api/v1/transactions`
* Header：`Idempotency-Key: <uuid>`（可选，移动端/网页端保存按钮必传）
* 请求：
  ```json
  {
    "tx_type": "EXPENSE",
    "amount_cents": 3500,
    "account_id": 1,
    "to_account_id": null,
    "category_id": 11,
    "occurred_at": "2026-03-15T12:30:00+08:00",
    "merchant": "",
    "note": "午餐"
  }
  ```
* 校验：
  * `amount_cents > 0`。
  * `TRANSFER` 时必须传 `to_account_id` 且 `to_account_id != account_id`，且 `category_id` 为 `null`。
  * `EXPENSE` / `INCOME` / `REFUND` 时必须传二级分类 `category_id`（`EXPENSE` 和 `REFUND` 对应 `flow_type='EXPENSE'` 分类；`INCOME` 对应 `flow_type='INCOME'` 分类）。
* 返回：`201` 流水对象（幂等命中返回 `200` 原流水对象）。

### `PUT /api/v1/transactions/{id}`
* 请求体同 `POST`，全量更新单笔流水；同一事务内反向冲销旧余额影响并应用新影响。

### `DELETE /api/v1/transactions/{id}`
* 同一事务内删除流水并反向冲销账户余额，返回 `204`。

### `POST /api/v1/transactions/batch-category`
* 批量修改分类（仅允许非 `TRANSFER` 流水）：
* 请求：`{ "transaction_ids": [501, 502], "category_id": 12 }`
* 校验：所有目标流水必须属于当前用户、类型与新分类 `flow_type` 兼容（`EXPENSE`/`REFUND` $\leftrightarrow$ `EXPENSE`；`INCOME` $\leftrightarrow$ `INCOME`），否则整批报错 `400`。
* 返回：`200 { "updated_count": 2 }`

---

## 6. 账单导入与批次撤销（`/imports`）

### `POST /api/v1/imports/preview`
* `multipart/form-data`：`source` (`WECHAT` | `ALIPAY`) + `file`（`.xlsx` / `.csv`）
* 行为：调用对应平台解析器 $\rightarrow$ 四级归类 $\rightarrow$ 查重（对比 `transactions` 唯一索引）$\rightarrow$ 写入 `import_batches(status='PREVIEW')` 与 `import_staging_rows`，**不写正式表**。
* 返回：
  ```json
  {
    "batch_id": 8,
    "source": "WECHAT",
    "filename": "微信支付账单.xlsx",
    "summary": {
      "total_rows": 150,
      "invalid_rows": 6,
      "duplicate_rows": 4,
      "valid_rows": 140,
      "expense_cents": 452300,
      "income_cents": 120000,
      "refund_cents": 18500,
      "transfer_count": 12,
      "unconfirmed_count": 7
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
        "raw_pay_method": "零钱",
        "suggested_account_id": 1,
        "suggested_to_account_id": null,
        "suggested_category_id": 45,
        "match_source": "KEYWORD_RULE",
        "is_duplicate": false
      }
    ]
  }
  ```

### `POST /api/v1/imports/{batch_id}/commit`
* 请求：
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
        "remember_merchant": true
      }
    ]
  }
  ```
* 行为（单个数据库事务）：
  1. 校验批次状态必须为 `PREVIEW`（否则 `409`）。
  2. 保存勾选 `remember=true` 的支付方式映射与 `remember_merchant=true` 的商户分类规则。
  3. 对 `include=true` 的行执行入库：若已命中 `(user_id, source, external_tx_id)` 唯一索引则跳过并计入 `skipped_rows`（使用 `ON CONFLICT DO NOTHING RETURNING id`），仅对实际插入成功的行计算并原子更新关联账户余额。
  4. 更新 `import_batches` 为 `COMMITTED`。
* 返回：`200 { "batch_id": 8, "imported_rows": 136, "skipped_rows": 4 }`

### `GET /api/v1/imports/batches`
* 返回历史 `COMMITTED` 与 `ROLLED_BACK` 批次列表（按 `created_at DESC`）。

### `POST /api/v1/imports/{batch_id}/rollback`
* 行为（单个数据库事务）：校验批次状态为 `COMMITTED` $\rightarrow$ 查出该批次全部 `transactions` $\rightarrow$ 按账户升序锁行并反向冲销全部余额增量 $\rightarrow$ 删除该批次流水 $\rightarrow$ 置批次为 `ROLLED_BACK`。
* 返回：`200 { "batch_id": 8, "deleted_rows": 136, "status": "ROLLED_BACK" }`

---

## 7. 统一统计报表与预算（`/stats`, `/budgets`）

### `GET /api/v1/stats/monthly`
* Query：`month=YYYY-MM`（必填）
* 返回：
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
        "gross_expense_cents": 160000,
        "refund_cents": 5000,
        "net_expense_cents": 155000
      }
    ]
  }
  ```

### `GET /api/v1/stats/trend`
* Query：`months=6|12`（默认 `6`），`end_month=YYYY-MM`（默认当前东八区月）
* 返回：`{ "items": [ { "month": "2025-10", "net_expense_cents": 420000, "income_cents": 1500000, "balance_cents": 1080000 }, ... ] }`

### `GET /api/v1/budgets`
* Query：`month=YYYY-MM`
* 返回（预算消耗与 `stats/monthly` 严格同源）：
  ```json
  {
    "month": "2026-03",
    "total_budget": {
      "budget_cents": 600000,
      "spent_cents": 480000,
      "remaining_cents": 120000,
      "usage_percent": 80.0,
      "status": "WARNING"
    },
    "category_budgets": [
      {
        "category_l1_id": 10,
        "category_l1_name": "餐饮美食",
        "budget_cents": 150000,
        "spent_cents": 155000,
        "remaining_cents": -5000,
        "usage_percent": 103.33,
        "status": "OVER"
      }
    ]
  }
  ```
  注：未设置总预算时 `total_budget.budget_cents = null`, `status = "UNSET"`；未设置分类预算的分类同样返回 `budget_cents = null`, `status = "UNSET"`。

### `PUT /api/v1/budgets`
* 请求：`{ "month": "2026-03", "category_l1_id": null, "amount_cents": 600000 }`（`amount_cents: null` 表示清除该项预算）。

### `POST /api/v1/budgets/copy-previous`
* 请求：`{ "month": "2026-04" }`（将上月全部预算复制到目标月，覆盖或跳过由服务端显式覆盖目标月配置）。
