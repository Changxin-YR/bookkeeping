# T002 执行报告

## 设计基线与范围

- 已读取 `AGENTS.md`、`.collab/state.json`、`.collab/tasks/T002/task.md`、当前设计 `VERSION.json`，以及 `TECH_SPEC.md` §4.1、§4.4、`API_SPEC.md` §1.1、§5、§7 和对应验收条目。
- 当前设计基线为 `v4 / APPROVED`。
- 本次只修改 `backend/`，并按用户要求新增本报告。未修改 `0001_initial.py`、`frontend/`、`deploy/`、`.collab/design/`、`.collab/decisions/` 或 `.collab/state.json`。未执行 `git commit`、`push`、`reset --hard`、`checkout --`、`clean` 或 `stash`。

## 实施内容

### 路由与接口

- `backend/app/main.py`
  - CORS `allow_methods` 增加 `PUT`。
  - 注册 `/transactions`、`/stats`、`/budgets` 路由。
- 新增 `backend/app/routers/transactions.py`
  - 流水列表、创建、修改、删除和批量改分类。
  - 列表返回分页前的 `scope_net_expense_cents` 与 `scope_income_cents`。
- 新增 `backend/app/routers/stats.py`
  - 月度统计和 6/12 月趋势。
- 新增 `backend/app/routers/budgets.py`
  - 预算查询、原子 upsert/清除和 `copy-previous`。

### 流水与余额引擎

- 新增 `backend/app/services/ledger.py`
  - `EXPENSE`、`INCOME`、`REFUND`、`TRANSFER` 的整数分余额增量。
  - 单笔 `PUT`、`DELETE` 先锁目标 `transactions` 行，再按去重后的 `account_id ASC` 锁账户。
  - 锁查询使用 `populate_existing`，确保并发等待后读取锁定行的最终值。
  - 账户变更、金额变更、类型变更、转账、退款和删除均在同一事务内更新流水与余额。
  - `Idempotency-Key` 绑定 `(user_id, scope, idem_key)`，请求体使用规范化 JSON SHA-256，保存 7 天表内响应快照。
  - 同 key 同 payload 返回原响应，同 key 不同 payload 返回 `409 IDEMPOTENCY_KEY_REUSED`。并发首次写入的唯一键竞态会回读已提交快照，不会重复扣款。
  - 新写入拒绝归档账户、归档分类和归档一级分类下的二级分类。历史流水在保留原归档对象 ID 时允许编辑，改指向其他归档对象会返回 `409 RESOURCE_ARCHIVED`。
  - 批量改分类先锁定全部目标流水并完成整批校验，拒绝 `TRANSFER` 和方向不匹配，校验失败不产生部分更新。

### 统计与预算引擎

- 新增 `backend/app/services/stats.py`
  - `TransactionScope` 统一承载月份、类型、一级分类、二级分类、账户、关键词和导入批次筛选。
  - 月份边界固定使用 UTC+8 左闭右开区间，筛选不排除归档账户或分类。
  - 月度总览按整数分计算 gross expense、refund、net expense、income、balance，并按一级支出分类聚合，归档一级分类流水会继续展示。
  - 趋势接口补齐连续 6/12 个月零值月份。
  - 预算状态边界使用整数比较，`80%` 为 `WARNING`，`100%` 及以上为 `OVER`。百分比展示使用 Decimal 计算，负净支出显示 `0.0%`，剩余金额使用 `budget - spent`。
  - `amount_cents: null` 原子清除预算。`copy-previous` 使用固定 `REPLACE` 语义，仅复制未归档一级分类和总预算。上月没有预算时返回 `PREVIOUS_MONTH_NO_BUDGET`。
  - 预算列表包含全部启用支出一级分类，以及当月有预算或有实际消耗的归档支出一级分类。

### 数据模型与测试结构

- 新增 `backend/app/schemas/transactions.py`、`stats.py`、`budgets.py`。
- 新增 `backend/app/services/__init__.py`。
- 新增 `backend/tests/test_t002.py`，覆盖余额守恒、并发 `PUT`/`DELETE`、并发幂等键、归档历史编辑、三数严格相等、UTC+8 跨月退款、批量分类原子性、预算阈值/负净支出/清除/沿用替换和用户 A/B 隔离。

## 验证结果

执行环境中的 PostgreSQL 版本为 `16.16 (Debian 16.16-1.pgdg13+1)`。

```text
python -m compileall -q app tests
python -m pytest -q

18 passed, 4 warnings in 3.86s
```

现有 4 个警告来自 FastAPI `on_event` 弃用、Starlette TestClient 与 httpx 兼容提示，以及 Alembic `path_separator` 提示。它们不影响本轮测试结果。

## 施工决策

- API 规格没有给出趋势响应 JSON 示例，采用 `{ "months": [...] }`，每个点包含月度统计的五个整数金额字段。
- 预算 `PUT` 按规格中的“返回删除后的 UNSET 预算对象”返回单个 `BudgetItem`。预算查询与 `copy-previous` 返回 `{ "month", "total", "categories" }`。
- 归档一级分类视为其二级分类写入路径上的归档资源。历史流水保留原二级分类 ID 时继续允许编辑。
- 未修改全局错误码文件。`PREVIOUS_MONTH_NO_BUDGET` 在服务层提供了明确消息，其他 T002 错误沿用现有错误信封和错误码。

STATUS: READY_FOR_ACCEPTANCE
