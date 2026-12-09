# T001 执行报告 02

## 设计基线

本轮读取了 `.collab/state.json`、`.collab/design/current/VERSION.json` 和 `.collab/design/current/TECH_SPEC.md` §3。当前设计为 `v4 / APPROVED`，本轮实现只依据 `.collab/design/current/`，未修改 `.collab/design/`、`.collab/decisions/` 或 `.collab/state.json`。

## 实施变更

- `backend/alembic/versions/0001_initial.py`
  - `transactions.refund_target_type` 改为普通可空 `VARCHAR(16)`。
  - `import_staging_rows.suggested_refund_target_type` 改为普通可空 `VARCHAR(16)`。
  - 两个退款类型列均补充 v4 成对 `CHECK` 约束。
  - `transactions` 退款复合外键改为 `ON DELETE SET NULL (refund_of_transaction_id, refund_target_type)`。
  - `import_staging_rows` 退款复合外键改为 `ON DELETE SET NULL (suggested_refund_of_id, suggested_refund_target_type)`。
- `backend/app/models.py`
  - ORM 字段与 v4 DDL 同步为普通可空列。
  - ORM 约束同步为成对 `CHECK` 与列级 `SET NULL` 删除动作。
- `backend/tests/test_t001.py`
  - 迁移断言改为验证 v4 的普通可空退款类型列和两个退款复合外键。
  - 增加删除原消费后两组退款 ID 与类型列同时置空的数据库行为测试。
- `backend/alembic/__init__.py`
  - 移除项目脚本目录中的包初始化文件，避免遮蔽虚拟环境内的 Alembic 包，恢复 pytest 对 `alembic.command` 的正常导入。

## PostgreSQL 16 验证

在 Docker `postgres:16.16` 容器中创建全新的 `bookkeeping_t001_v4` 数据库，并从空库执行了：

```text
alembic upgrade head
```

迁移成功完成。独立 SQLAlchemy 验证结果如下：

- 业务表数量为 12，表名与设计 DDL 完全匹配。
- 两个退款类型列均为普通可空列，不是生成列。
- `transactions` 退款复合外键包含 `refund_of_transaction_id` 与 `refund_target_type`，删除动作同时置空两列。
- `import_staging_rows` 退款复合外键包含 `suggested_refund_of_id` 与 `suggested_refund_target_type`，删除动作同时置空两列。
- `fk_transactions_import_staging` 存在，且对 `import_staging_id` 使用 `ON DELETE SET NULL`。
- 插入原消费、正式退款和暂存退款后删除原消费，正式退款的两列与暂存退款的两列均读取为 `NULL`。

## pytest 验证

在上述迁移后的数据库上运行完整套件：

```text
pytest
```

结果为 `9 passed, 4 warnings`。套件覆盖 JWT 启动校验、登录与 401 错误、账户和分类 CRUD、用户 A/B 租户隔离、删除与归档冲突码、错误信封格式，以及本轮退款复合外键和删除置空行为。

现有警告来自 FastAPI `on_event` 弃用提示、Starlette TestClient 与 httpx 的兼容提示，以及 Alembic `path_separator` 配置提示，不影响本轮验收结果。

本轮未执行 git commit、push、reset、checkout 或 clean，也未把数据库凭据或 JWT 测试值写入仓库文件。

STATUS: READY_FOR_ACCEPTANCE
