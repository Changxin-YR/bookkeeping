# T002 — 流水 CRUD、余额原子联动与行锁、幂等键、统一统计与预算引擎

## 1. 权威设计基线
* 仅以 `.collab/design/current/`（当前已锁版 `v4 / APPROVED`）为准：
  * `TECH_SPEC.md` §4.1（余额原子联动、严格锁顺序、归档写保护、幂等键）, §4.4（共享 `TransactionScope` 契约、UTC+8 左闭右开月度边界、预算公式）
  * `API_SPEC.md` §1.1（错误码注册表）, §5（`/transactions` 全套接口）, §7（`/stats/monthly`, `/stats/trend`, `/budgets`, `PUT /budgets`, `POST /budgets/copy-previous`）
  * `ACCEPTANCE_CRITERIA.md`：`AC-LED-01`、`AC-LED-02`、`AC-LED-03`、`AC-STAT-01`、`AC-STAT-02`、`AC-STAT-03`（批量改分类后端部分）、`AC-STAT-04`（预算后端计算、归档分类与沿用上月）

## 2. 允许修改/新建的文件范围
* 仅限 `backend/` 目录下文件：
  * `backend/app/main.py`（注册 `transactions`、`stats`、`budgets` 路由；顺手在 `CORSMiddleware.allow_methods` 补上 `"PUT"`）
  * `backend/app/services/ledger.py`（流水创建/修改/删除/批量改分类；先 `FOR UPDATE` 锁 `transactions` 行再按 `account_id ASC` 锁账户；`Idempotency-Key` 规范化 payload 哈希与 7 天留存；归档对象写保护，含 `PUT` 允许保留原归档对象不变的规则）
  * `backend/app/services/stats.py`（共享 `TransactionScope` 查询构造器；月度总览、一级分类聚合、6/12 月趋势、预算消耗与预警状态全整数比较）
  * `backend/app/schemas/`（`transactions.py`, `stats.py`, `budgets.py`）
  * `backend/app/routers/`（`transactions.py`, `stats.py`, `budgets.py`）
  * `backend/tests/test_t002.py`（完整集成测试与并发测试）

## 3. 本期明确不做（Out of Scope）
* 不实现微信/支付宝解析器、四级归类、预览/入库/整批撤销（留给 `T003`）。
* 不修改数据库表结构（`0001_initial.py` 已在 `T001` 锁定）。
* 不动 `frontend/`、`deploy/`、`.collab/design/`、`.collab/decisions/`、`.collab/state.json`。
* 禁止无用防御性编程与浮点运算（所有金额与预警百分比边界比较严禁 `float` 参与判断）。

## 4. 验收与自检命令
在 PostgreSQL 16 上跑通 `pytest`（`test_t001.py` + `test_t002.py` 全部通过），必须覆盖：
1. **余额守恒（AC-LED-01）**：连续执行新增支出 $\rightarrow$ 改金额 $\rightarrow$ 改账户 $\rightarrow$ 改类型（含转成/转出 `TRANSFER` 与 `REFUND`）$\rightarrow$ 删除流水，核对 `initial_balance + INCOME - EXPENSE + TRANSFER_IN - TRANSFER_OUT + REFUND == current_balance` 误差 0 分。
2. **并发不漂移（AC-LED-01）**：多线程并发对同一条流水执行 `PUT`（不同金额）以及 `PUT` + `DELETE` 竞争，最终 `current_balance` 与流水重算结果误差 0 分。
3. **幂等键（AC-LED-02）**：同 `Idempotency-Key` + 同 payload 连发 5 次仅写 1 条流水、扣款 1 次；同 key + 不同 payload 返回 `409 IDEMPOTENCY_KEY_REUSED`；删除该流水后重放旧 key 不会重建新流水。
4. **归档写保护与历史编辑（AC-LED-03）**：新建流水引用归档账户/分类报 `409 RESOURCE_ARCHIVED`；编辑历史流水仅改备注时允许保留原归档账户/分类，改为其他归档对象报 `409 RESOURCE_ARCHIVED`。
5. **三数严格相等与 UTC+8 边界（AC-STAT-01, AC-STAT-02）**：包含已归档分类流水、跨月 `23:59:59+08:00` / `00:00:00+08:00` 边界、跨月退款、分页列表，验证 `stats/monthly.net_expense_cents == SUM(categories[].net_expense_cents) == transactions?month=... 的 scope_net_expense_cents`。
6. **批量改分类与预算（AC-STAT-03, AC-STAT-04）**：批量改分类拒绝 `TRANSFER` 与方向不匹配（整批不修改）；预算 `80%` 临界 `WARNING`、`100%` `OVER`、负净支出 `usage_percent == 0.0` 且 `remaining_cents == budget - spent`、`amount_cents: null` 原子清除、`copy-previous` 固定 `REPLACE`（上月无预算报 `404 PREVIOUS_MONTH_NO_BUDGET`）、归档一级分类允许清除但禁止设新金额。
7. **租户隔离（AC-SYNC-02）**：用户 A 无法读/改/删/统计用户 B 的流水与预算。
8. 完成后按 `AGENTS.md` 将执行报告写入 `.collab/tasks/T002/summary-manual-01.md`，最后一行输出 `STATUS: READY_FOR_ACCEPTANCE` 或 `STATUS: BLOCKED_BY_DESIGN`。
