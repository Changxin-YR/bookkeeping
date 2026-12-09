# T002 执行报告（手动修复第 2 轮）

## 设计基线与验收输入

- 已读取 `.collab/state.json`、`.collab/design/current/VERSION.json` 和 `.collab/tasks/T002/acceptance-r1.md`。
- 当前设计基线为 `v4 / APPROVED`，T002 验收状态为 `REWORK`。
- 本轮仅处理验收报告中的 AC-01 与 AC-02，并补齐指定集成测试。未修改 `.collab/design/`、`.collab/decisions/` 或 `.collab/state.json`。

## 修复内容

### AC-01

- `backend/app/services/stats.py` 补全 `or_` 导入，使账户双边筛选和关键词筛选可以正常构造 SQL 条件。
- `backend/tests/test_t002.py` 新增 `test_transaction_list_scope_matches_transfer_accounts_and_text_fields`。
  - 创建一条以目标账户为 `account_id` 的转出 `TRANSFER` 流水。
  - 创建一条以目标账户为 `to_account_id` 的转入 `TRANSFER` 流水。
  - 验证 `GET /api/v1/transactions?account_id=<id>` 同时返回两条流水。
  - 创建 `merchant` 和 `note` 分别命中关键词的流水，验证 `GET /api/v1/transactions?keyword=<text>` 同时返回两条流水。

### AC-02

- `copy_previous_budgets` 先生成可复制项集合，只保留总预算和未归档的一级支出分类预算。
- 当可复制项为空时，在读取或删除目标月预算前返回 `404 PREVIOUS_MONTH_NO_BUDGET`。
- 可复制项非空时，先 flush 目标月删除，再写入复制项，避免总预算唯一索引在同一事务中发生插入冲突。
- `backend/tests/test_t002.py` 新增 `test_copy_previous_budgets_preserves_target_when_source_only_has_archived_budget`，验证上月只有已归档分类预算时返回 404，目标月原有预算仍然保留。

## 验证结果

在 `backend/.venv` 激活后执行用户指定命令 `python -m pytest -q`。

```text
20 passed, 4 warnings in 4.43s
```

另已执行：

```text
python -m compileall -q backend/app backend/tests
```

编译检查通过。4 个警告来自现有的 FastAPI `on_event` 弃用、Starlette 与 httpx 兼容提示，以及 Alembic `path_separator` 提示，不影响测试结果。

STATUS: READY_FOR_ACCEPTANCE
