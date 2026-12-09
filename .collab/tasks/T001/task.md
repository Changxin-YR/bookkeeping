# T001 — 后端底座、PostgreSQL 16 DDL 迁移、鉴权、账户与两级分类

## 1. 权威设计基线
* 仅以 `.collab/design/current/`（当前已锁版 `v4 / APPROVED`）为准：
  * `TECH_SPEC.md` §1, §2, §3（全部 12 张表 DDL）, §5.1, §5.2（CORS 白名单）, §6
  * `API_SPEC.md` §1（统一错误信封与错误码注册表）, §2（`/health`, `/auth/login`, `/auth/me`）, §3（`/accounts`）, §4（`/categories`）
  * `ACCEPTANCE_CRITERIA.md`：`AC-LED-03`（基础删除/归档约束部分）、`AC-SYNC-02`（JWT 鉴权与用户 A/B 租户隔离）

## 2. 允许修改/新建的文件范围
* 仅限 `backend/` 目录下文件：
  * `backend/pyproject.toml`
  * `backend/alembic.ini`、`backend/alembic/`（含完整 PostgreSQL 16 初始迁移脚本，覆盖全部 12 张表、复合外键、生成列、索引与 `fk_transactions_import_staging`）
  * `backend/app/config.py`（环境变量加载 + 启动校验 `JWT_SECRET >= 32` 字符 + `TZ=Asia/Shanghai` + `CORS_ALLOW_ORIGINS`）
  * `backend/app/db.py`、`backend/app/models.py`、`backend/app/errors.py`、`backend/app/main.py`
  * `backend/app/schemas/`（auth, accounts, categories, common）
  * `backend/app/routers/`（health, auth, accounts, categories）
  * `backend/app/cli.py`（`seed-user` 创建账号、`seed-defaults` 初始化随手记风格默认两级分类与内置纯子串关键词规则、`cleanup-expired` 骨架/实现）
  * `backend/tests/`（`conftest.py` 暴露供 T002/T003 复用的用户 A/B、账户、两级分类夹具 + T001 全套集成测试）

## 3. 本期明确不做（Out of Scope）
* 不实现流水 CRUD / 余额联动 / 统计与预算接口（留给 `T002`）。
* 不实现微信/支付宝解析器与导入批次接口（留给 `T003`）。
* 不动 `frontend/`、`deploy/`、`.collab/design/`、`.collab/decisions/`、`.collab/state.json`。
* 禁止无用防御性编程（不重复手写已被 Pydantic / PostgreSQL 约束覆盖的冗余校验，不引入 v2 抽象层）。

## 4. 验收与自检命令
1. 在 PostgreSQL 16 上执行 `alembic upgrade head`（确认全部 12 张表、`GENERATED ALWAYS AS ... STORED`、`ON DELETE SET NULL (col)` 与 `fk_transactions_import_staging` 零报错创建）。
2. 执行 `pytest` 覆盖并全部通过：
   * `JWT_SECRET < 32` 启动 fail-fast 校验；
   * `POST /auth/login` 返回 `expires_in`/`expires_at`，过期/伪造 Token 返回 `401 TOKEN_EXPIRED`/`INVALID_TOKEN`；
   * `GET /accounts` 返回 `total_balance_cents`（含归档账户）与 `active_balance_cents`；
   * 用户 A 无法读取/修改/删除用户 B 的账户与分类（服务层与数据库复合外键双重验证）；
   * 删除无流水账户/分类返回 `204`（级联清辅助表），删除有 L2 子分类的 L1 返回 `409 CATEGORY_HAS_CHILDREN`，向归档父分类下建子分类返回 `409 RESOURCE_ARCHIVED`；
   * 错误响应信封严格包含 `code`、`message`、`detail`。
3. 完成后按 `AGENTS.md` 将总结写入 `.collab/tasks/T001/summary-manual-01.md`（若由手动 Codex 执行）。
