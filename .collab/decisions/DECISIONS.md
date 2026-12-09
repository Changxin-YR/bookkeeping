# Design decisions log (Gemini)

For every Codex review issue (CR-xxx) and feedback item (FB-xxx) record one row. Never delete rows; add new sections per version.

## vN → vN+1 (date)

| Issue | Severity | Decision | Change made / reason | Needs user? |
|---|---|---|---|---|
| CR-001 | MAJOR | ACCEPT / MODIFY / REJECT / USER_DECISION | … | no |


## v1 → v2 (2026-12-08) — Address CODEX_REVIEW-v1 & FB-R-v1-01

| Issue | Severity | Decision | Change made / reason | Needs user? |
|---|---|---|---|---|
| CR-001 | BLOCKER | ACCEPT | 为 `accounts`/`categories`/`import_batches`/`transactions` 增加 `UNIQUE (user_id, id)`，全部业务外键升级为复合外键 `(user_id, ref_id)`；`import_staging_rows` 补 `user_id` 并建复合外键 `(user_id, batch_id)`；所有写接口强制校验归属。 | no |
| CR-002 | BLOCKER | ACCEPT | 明确并发锁顺序：单笔 PUT/DELETE 先 `SELECT ... FROM transactions ... FOR UPDATE` 再按 `account_id ASC` 锁账户；批次撤销先锁 `import_batches`，再按 `id ASC` 锁成员 `transactions`，最后按 `account_id ASC` 锁账户。 | no |
| CR-003 | BLOCKER | ACCEPT | 导入流水记录 `import_staging_id` 与不可变 `import_fingerprint`（核心财务字段 SHA-256）；撤销时校验成员数等于 `imported_rows` 且指纹未变，否则整体拒绝并返回 `409 BATCH_MUTATED`（列明冲突流水），不做部分删除。 | no |
| CR-004 | MAJOR | ACCEPT | `idempotency_keys` 改为 `(user_id, scope, idem_key)` + `request_hash` + 响应快照，移除对 `transactions` 的级联删除，保留期 7 天；同 key 不同 payload 返回 `409 IDEMPOTENCY_KEY_REUSED`；`commit`/`rollback` 补幂等重放语义。 | no |
| CR-005 | BLOCKER | ACCEPT | 移除依赖文件行顺序的 `:seq`；使用带命名空间的稳定事件 ID（`PAY:`/`TRANSFER:`/`REFUND:`），退款优先取稳定退款/商户单号否则 `REFUND:<parent>:<epoch>:<amount>`；空/占位单号使用规范化字段哈希并标记 `is_hash_id`，同文件哈希碰撞标记 `id_collision` 进入待确认。 | no |
| CR-006 | BLOCKER | ACCEPT | 正式 `transactions` 增加 `parent_external_tx_id` 与 `refund_of_transaction_id`（复合外键 `ON DELETE SET NULL`）；明确双平台原消费行与退款入账行判定规则；仅按 `parent_external_tx_id` 高置信度回溯，移除按最近商户猜测的逻辑。 | no |
| CR-007 | MAJOR | ACCEPT | 在 `TECH_SPEC` 补充微信 XLSX/CSV 与支付宝 CSV 必需列/可选列别名矩阵，缺必需列直接报 `400 MISSING_REQUIRED_COLUMNS`；时间解析明确兼容 `datetime`/`date`/Excel 序列号与带时区字符串。 | no |
| CR-008 | MAJOR | ACCEPT | 金额转分校验 `Decimal * 100` 必须为严格整数且 `> 0`，超过两位小数直接报 `400 INVALID_AMOUNT_PRECISION`（含行号与原值），禁止静默截断。 | no |
| CR-009 | MAJOR | ACCEPT | 拆分 `payment_account_mappings`（单边支付方式）与 `transfer_account_mappings`（双边转账 `from_account_id` + `to_account_id`，按来源+交易类型+支付方式+对手方建键），与 PRD/UI 承诺完全对齐。 | no |
| CR-010 | BLOCKER | ACCEPT | `commit` 定义 `rows` 为批次全部非重复暂存行的完整决策集；锁 batch 后统一校验归属、行完整性、归档状态、类型匹配、转账双边，失败整批回滚并返回 `422 IMPORT_VALIDATION_FAILED` 及逐行 detail。 | no |
| CR-011 | MAJOR | ACCEPT | `categories` 增加 `level SMALLINT (1|2)` 与复合唯一键 `(user_id, id, flow_type, level)`；`transactions` 与 `budgets` 通过生成列 + 复合外键在数据库层声明式强制流水只挂 L2、预算只挂 L1 EXPENSE（零触发器）；`budgets` 列名统一为 `category_l1_id`。 | no |
| CR-012 | MAJOR | ACCEPT | 明确依赖策略：仅 `transactions` 对账户/分类保持 `ON DELETE RESTRICT`，辅助规则/映射/预算表对无流水对象的删除采用 `ON DELETE CASCADE`；删除仍有子分类的 L1 返回 `409 CATEGORY_HAS_CHILDREN`。 | no |
| CR-013 | MAJOR | ACCEPT | 明确归档语义：新写入拒绝归档对象返回 `409 RESOURCE_ARCHIVED`（编辑历史流水允许保持原归档对象不变）；`total_balance_cents` 始终含全部账户（并附 `active_balance_cents`）；历史报表/流水聚合始终含归档分类，预算页展示全部启用 L1 及当月有消耗或有预算的归档 L1。 | no |
| CR-014 | MINOR | ACCEPT | `import_batches` 预览批次增加 `expires_at`（24 小时 TTL）及放弃接口 `DELETE /imports/{batch_id}`；过期提交返回 `410 PREVIEW_EXPIRED`；预览 `is_duplicate` 定义为提示值，提交时由 DB 唯一索引权威裁决。 | no |
| CR-015 | BLOCKER | ACCEPT | 在 `services/stats.py` 定义共享 `TransactionScope` 查询契约，`GET /transactions`、`stats/monthly`、`stats/trend`、`budgets` 全部复用；明确列表汇总为分页前全筛选范围、`account_id` 匹配双边、归档分类不排除，保障三数严格相等。 | no |
| CR-016 | MAJOR | ACCEPT | 预算列统一为 `category_l1_id`；`amount_cents: null` 明确执行原子 `DELETE`；`copy-previous` 固定 `REPLACE` 语义（上月无预算报 `404 PREVIOUS_MONTH_NO_BUDGET`）；`UNSET` 分支显式返回 `null`；负数净支出 `remaining_cents = budget - spent`、`usage_percent = 0.0`、进度条 0%。 | no |
| CR-017 | MAJOR | ACCEPT | 明确 JWT HS256 必需 claims（`sub`/`iat`/`exp`/`iss`）、默认 30 天有效期（`JWT_EXPIRE_DAYS`）、30s 时钟容忍、启动校验 `JWT_SECRET >= 32` 字符；登录响应返回 `expires_in` 与 `expires_at`；401 区分 `TOKEN_EXPIRED` / `INVALID_TOKEN`。 | no |
| CR-018 | MAJOR | ACCEPT | 补全 Web / 安卓模拟器 / 安卓真机局域网调试与生产 HTTPS 策略、`androidScheme: 'https'`、debug/release 分离 `network_security_config.xml`、`CORS_ALLOW_ORIGINS` 白名单；切换 `serverUrl` 原子清空旧 Token 与状态。 | no |
| CR-019 | MAJOR | ACCEPT | 统一错误信封始终包含 `code`、`message`、`detail`；在 `API_SPEC` 增加完整稳定错误码注册表，补齐 `commit`/`rollback` 冲突 detail 结构。 | no |
| CR-020 | MAJOR | MODIFY | 移除 `keyword_rules.is_regex`（v1 仅用不区分大小写的纯子串匹配，按 `priority DESC, length(pattern) DESC, id ASC` 稳定排序），彻底消除 ReDoS 复杂度；明确 `merchant_rules` 为商户级默认规则并在 UI 提示；在 `ACCEPTANCE_CRITERIA` 固定版本化脱敏夹具与准确率分母公式。 | no |
| CR-021 | MINOR | ACCEPT | 设定上传上限：文件 `<= 10 MB`（`413 FILE_TOO_LARGE`）、行数 `<= 10,000`（`422 TOO_MANY_ROWS`），CSV 流式读取，解析失败回滚暂存事务。 | no |
| FB-R-v1-01 | BLOCKER | ACCEPT | 全部 21 项评审意见已在设计 `v2` 中闭环解决，反馈单标记 `RESOLVED in v2`。 | no |


## v2 → v3 (2026-12-08) — Close CODEX_REVIEW-v2 remaining MAJOR items

| Issue | Severity | Decision | Change made / reason | Needs user? |
|---|---|---|---|---|
| CR-006 / CR-023 | MAJOR | ACCEPT | `import_staging_rows` 增加 `UNIQUE (user_id, batch_id, id)` 及独立字段 `suggested_refund_of_staging_id`（与 `suggested_refund_of_id` 互斥）；`transactions.import_staging_id` 建复合外键 `(user_id, import_batch_id, import_staging_id)`；明确已提交/已撤销批次的 staging rows 保留不删；`commit` 明确两阶段插入（Pass 1 先插非退款行，Pass 2 插退款行并解析 `refund_of_transaction_id`）。 | no |
| CR-022 | MAJOR | ACCEPT | `transactions` 增加 `UNIQUE (user_id, id, tx_type)`、生成列 `refund_target_type`（非空固定 `'EXPENSE'`）、自引用与来源类型 `CHECK` 约束，并将 `refund_of_transaction_id` 复合外键升级为 `(user_id, refund_of_transaction_id, refund_target_type) REFERENCES transactions(user_id, id, tx_type) ON DELETE SET NULL (refund_of_transaction_id)`；`import_staging_rows.suggested_refund_of_id` 同步增加同等类型约束。 | no |
| CR-013 / CR-024 | MAJOR | ACCEPT | 对齐 `UI_SPEC.md` §6 与 `API_SPEC.md` §7：预算页展示全部启用支出一级分类及当月有预算或有消耗的归档支出一级分类；归档项带 `(已停用)` 标记，禁止新建/修改金额（对应 `409 RESOURCE_ARCHIVED`），允许清除已有预算（`amount_cents: null`）；同步补充到 `AC-STAT-04`。 | no |
| CR-021 | MAJOR | ACCEPT | 补齐解析与上传资源边界（归属 `T003` 实现）：单文件 `<= 10 MB`（`413 FILE_TOO_LARGE`）、行数 `<= 10,000`（`422 TOO_MANY_ROWS`）、单元格总数 `<= 300,000`（`422 TOO_MANY_CELLS`）、解析截止时间 `15s`（循环内检查，超时回滚报 `408 PARSE_TIMEOUT`）、单用户并发预览上限 `2`（`429 TOO_MANY_CONCURRENT_IMPORTS`）。 | no |
| CR-025 | MAJOR | ACCEPT | 在 `TECH_SPEC.md` §5.3 与 `T006` 中增加 `deploy/verify-restore.sh` 恢复冒烟演练脚本规格：创建隔离临时库 `bk_restore_verify` $\rightarrow$ 解压并 `pg_restore --exit-on-error` $\rightarrow$ 校验核心表可读与行数 $\rightarrow$ `trap EXIT` 自动删除临时库，失败返回非零退出码。 | no |


## v3 → v4 (2026-12-08) — Resolve FB-T001-01 (PG16 generated column + ON DELETE SET NULL)

| Issue | Severity | Decision | Change made / reason | Needs user? |
|---|---|---|---|---|
| FB-T001-01 | BLOCKER | ACCEPT | PostgreSQL 16 禁止含生成列的外键使用 `ON DELETE SET NULL`。将 `transactions.refund_target_type` 与 `import_staging_rows.suggested_refund_target_type` 改为普通可空列 + `CHECK ((ref_id IS NULL AND target_type IS NULL) OR (ref_id IS NOT NULL AND target_type = 'EXPENSE' AND tx_type = 'REFUND' ...))`，外键改为 `ON DELETE SET NULL (ref_id, target_type)`。零触发器，同时完整保留数据库级 `EXPENSE` 约束与自动置空语义。 | no |
