# T001 执行报告

## 执行范围

已按 `v3 / APPROVED` 读取并核对 `AGENTS.md`、`.collab/state.json`、T001 任务说明，以及当前设计目录中的 `VERSION.json`、`TECH_SPEC.md`、`API_SPEC.md`、`ACCEPTANCE_CRITERIA.md`。

施工只写入 `backend/`，并创建了 T001 所需的后端底座、12 表 Alembic 初始迁移、JWT/CORS 配置、认证、账户、分类、Seed CLI、数据库模型、错误信封、测试夹具和验收测试。未修改 `frontend/`、`deploy/`、`.collab/design/`、`.collab/decisions/`、`.collab/state.json`，未执行 git commit、push、reset、checkout 或 clean。

## 改动文件

- `backend/pyproject.toml`
- `backend/alembic.ini`
- `backend/alembic/env.py`
- `backend/alembic/versions/0001_initial.py`
- `backend/app/config.py`
- `backend/app/db.py`
- `backend/app/models.py`
- `backend/app/errors.py`
- `backend/app/main.py`
- `backend/app/cli.py`
- `backend/app/schemas/common.py`
- `backend/app/schemas/auth.py`
- `backend/app/schemas/accounts.py`
- `backend/app/schemas/categories.py`
- `backend/app/routers/health.py`
- `backend/app/routers/auth.py`
- `backend/app/routers/accounts.py`
- `backend/app/routers/categories.py`
- `backend/tests/conftest.py`
- `backend/tests/test_t001.py`
- `backend` 下对应的 `__init__.py` 文件
- `.collab/feedback/FB-T001-01.md`

## 迁移实测结果

已安装 Python 3.12 依赖，并在 Docker PostgreSQL 16 容器上执行：

```text
alembic upgrade head
```

结果为失败并回滚。PostgreSQL 16 拒绝 v3 要求的退款复合外键，因为该外键包含生成列 `refund_target_type`，同时使用 `ON DELETE SET NULL (refund_of_transaction_id)`。原始错误为：

```text
invalid ON DELETE action for foreign key constraint containing generated column
```

迁移在创建 `transactions` 表时停止，因此本轮没有声称 `fk_transactions_import_staging` 已完成实测。

## pytest 输出摘要

已完成 Python 语法编译检查和应用模块导入检查。由于迁移在真实 PostgreSQL 16 上被设计约束阻断，数据库 schema 未建立，按 T001 要求停止施工，未执行完整 pytest 验收套件。

## 自检结论

阻塞来自已批准设计中的 PostgreSQL 16 不兼容 DDL，不能通过工程层静默替换删除语义。已将证据、影响、可选方案和建议写入 `.collab/feedback/FB-T001-01.md`，等待设计方更新并重新批准兼容的约束方案。

STATUS: BLOCKED_BY_DESIGN
