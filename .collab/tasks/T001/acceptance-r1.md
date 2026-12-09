# T001 Acceptance Report — Round 1

- **Verdict**: `PASS`
- **Design baseline**: `v4 / APPROVED`
- **Inspected artifacts**:
  - `.collab/tasks/T001/summary-manual-02.md`
  - `backend/alembic/versions/0001_initial.py`
  - `backend/app/main.py`, `backend/app/routers/auth.py`, `backend/app/routers/accounts.py`, `backend/app/routers/categories.py`
  - `backend/tests/test_t001.py`
  - `git status --short`

## AC & Requirement Verification

| Item | Result | Evidence |
| :--- | :--- | :--- |
| 12 表 PostgreSQL 16 迁移与 `v4` 退款复合外键 | PASS | `0001_initial.py` 与 `TECH_SPEC.md` §3 完全一致；实测 PG 16.16 `alembic upgrade head` 通过，删除原消费后 `transactions` 与 `import_staging_rows` 退款 ID 与类型列均同步置空（`test_migration_has_all_tables_and_v4_refund_columns` & `test_deleting_refund_source_nulls_both_refund_target_columns`）。 |
| JWT 启动校验与登录/401 契约（AC-SYNC-02） | PASS | `config.py` + `auth.py` 校验 `JWT_SECRET >= 32`、HS256 + `iss=bookkeeping` + 30s leeway，返回 `expires_in`/`expires_at`，区分 `TOKEN_EXPIRED` / `INVALID_TOKEN`。 |
| 账户与两级分类租户隔离与删除/归档规则（AC-LED-03, AC-SYNC-02） | PASS | `accounts.py` / `categories.py` 全量按 `user_id` 过滤，结合数据库复合外键双重保护；`total_balance_cents` 含归档账户、`active_balance_cents` 仅启用账户；正确返回 `409 ACCOUNT_IN_USE` / `CATEGORY_IN_USE` / `CATEGORY_HAS_CHILDREN` / `RESOURCE_ARCHIVED`。 |
| 错误信封与范围纪律 | PASS | `main.py` 统一返回 `{code, message, detail}`；仅修改 `backend/`，无范围外改动，代码简洁无冗余防御性逻辑。 |

## Follow-up Note for T002 (Non-blocking)
- `backend/app/main.py` L30 `CORSMiddleware.allow_methods` 当前未包含 `"PUT"`；T002 新增 `PUT /api/v1/transactions/{id}` 与 `PUT /api/v1/budgets` 时一并补上 `"PUT"`。
