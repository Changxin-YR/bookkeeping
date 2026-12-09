# T002 Acceptance Report — Round 1

- **Verdict**: `FAIL`
- **Design baseline**: `v4 / APPROVED`
- **Inspected files**:
  - `.collab/tasks/T002/summary-manual-01.md`
  - `backend/app/services/ledger.py`, `backend/app/services/stats.py`
  - `backend/app/routers/transactions.py`
  - `backend/app/schemas/stats.py`, `backend/app/schemas/budgets.py`
  - `git status --short`

## AC Verification Table

| AC / Item | Result | Evidence |
| :--- | :--- | :--- |
| AC-LED-01（余额守恒 + 并发锁序） | PASS | `ledger.py` 先 `FOR UPDATE` + `populate_existing` 锁 `transactions`，再按 `sorted(account_ids)` 锁账户；`pytest` 18/18 通过含并发竞态测试。 |
| AC-LED-02（幂等键 + 并发防重 + 冲突） | PASS | `ledger.py` L350-417 完整实现 `(user_id, scope, idem_key)` + `request_hash` + 并发唯一键冲突回读快照。 |
| AC-LED-03（归档写保护 + 历史编辑例外） | PASS | `ledger.py` 拦截归档账户/分类及归档 L1 下 L2，允许 `PUT` 保留原归档 ID。 |
| AC-STAT-01（共享 `TransactionScope` 筛选） | **FAIL** | 见下方 `AC-01`：`stats.py` 缺少 `or_` 导入，按 `account_id` 或 `keyword` 筛选直接抛出 `NameError`（500）。 |
| AC-STAT-02（UTC+8 跨月与跨月退款） | PASS | `month_bounds` 严格东八区左闭右开 `[start, next_start)`。 |
| AC-STAT-03 / AC-STAT-04（批量改分类与预算） | PASS (with note) | 阈值全整数比较、负净支出、清除、归档项均符合设计；见下方 `AC-02` 边界建议。 |
| 范围纪律 | PASS | 仅修改 `backend/`，未碰 `0001_initial.py` 及其他目录。 |

## Findings to Fix (Rework)

### AC-01 [BLOCKER] `stats.py` 漏导 `or_`，`account_id` 与 `keyword` 筛选运行时 500 崩溃
- **Location**: `backend/app/services/stats.py` L9（导入行）与 L116、L119（`build_tx_scope`）
- **Evidence**: L9 仅导入了 `from sqlalchemy import and_, case, func, select`，未导入 `or_`；但 L116（`account_id` 双边匹配）和 L119（`keyword` 模糊匹配）均直接调用 `or_(...)`。
- **Expected**: 导入 `or_`；并在 `backend/tests/test_t002.py` 补充集成测试，实测 `GET /api/v1/transactions?account_id=<id>`（验证能命中作为 `account_id` 与 `to_account_id` 两侧的 `TRANSFER` 流水）及 `GET /api/v1/transactions?keyword=<text>`（验证命中 `merchant` 与 `note`）。

### AC-02 [MINOR] `copy_previous_budgets` 应先过滤可复制项再清空目标月
- **Location**: `backend/app/services/stats.py` L405-441
- **Evidence**: 若上月仅存在已归档分类的预算，当前代码会先清空目标月全部预算再跳过所有归档项，导致目标月被静默清空。
- **Expected**: 先筛选出有效可复制的 `copyable_rows`（总预算 + 未归档 L1 支出分类预算），若 `copyable_rows` 为空则返回 `404 PREVIOUS_MONTH_NO_BUDGET` 且不删除目标月现有预算。

## Confirmed Response Schema Alignment (No Change Needed)
- 接受本轮实现的趋势响应 `{ "months": [...] }` 与预算响应 `{ "month", "total", "categories" }` 及 `PUT /budgets` 返回单个 `BudgetItem`，后续 `T005` 前端直接对齐此结构。
