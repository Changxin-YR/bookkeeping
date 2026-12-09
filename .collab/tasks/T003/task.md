# T003 — 微信 & 支付宝隔离解析器、四级归类、双边映射、两阶段提交与防篡改撤销

## 1. 权威设计基线
* 仅以 `.collab/design/current/`（当前已锁版 `v4 / APPROVED`）为准：
  * `TECH_SPEC.md` §4.1（`commit` 两阶段插入、`rollback` 锁顺序与 `import_fingerprint` 防篡改校验、幂等键）, §4.2（双平台物理隔离解析器、资源/超时/并发上限、必需/可选列别名矩阵、严格两位小数转分、跨文件稳定事件 ID）, §4.3（四级确定性归类管线、高置信度退款回溯、双边转账账户自动回填）
  * `API_SPEC.md` §1.1（完整错误码注册表）, §6（`POST /imports/preview`, `DELETE /imports/{batch_id}`, `POST /imports/{batch_id}/commit`, `GET /imports/batches`, `POST /imports/{batch_id}/rollback`）
  * `ACCEPTANCE_CRITERIA.md`：`AC-IMP-01` ~ `AC-IMP-08`

## 2. 允许修改/新建的文件范围
* 仅限 `backend/` 目录下文件：
  * `backend/app/main.py`（注册 `imports` 路由）
  * `backend/app/parsers/__init__.py`、`base.py`（CSV 流式 `utf-8-sig`/`gb18030` 解码、文本清洗、严格两位小数 `Decimal` 转分、XLSX `datetime`/`date`/Excel 序列号与带时区字符串时间解析、稳定事件 ID 与哈希构造、资源/单元格/15s 截止时间检查）
  * `backend/app/parsers/wechat.py`（微信 `.xlsx` 与 `.csv` 独立解析器，物理隔离）
  * `backend/app/parsers/alipay.py`（支付宝 `.csv` 独立解析器，物理隔离）
  * `backend/app/services/categorizer.py`（高置信度退款回溯 + 1. `merchant_rules` $\rightarrow$ 2. `keyword_rules` 纯子串 `priority DESC, length DESC, id ASC` $\rightarrow$ 3. 平台原生分类映射 $\rightarrow$ 4. 无商品说明个人扫码置顶 `UNCONFIRMED` + 单边/双边转账映射回填）
  * `backend/app/services/import_service.py`（单用户并发上限 `2` 保护、预览暂存 24h TTL、放弃预览、权威逐行校验、`commit` 两阶段插入 Pass 1 非退款 / Pass 2 退款解析 `refund_of_transaction_id` + `refund_target_type='EXPENSE'` + `import_staging_id` + `import_fingerprint` + `ON CONFLICT DO NOTHING` + 仅对实际插入行锁账户更新余额、`rollback` 防篡改校验 `409 BATCH_MUTATED`、幂等重放）
  * `backend/app/schemas/imports.py`、`backend/app/routers/imports.py`
  * `backend/tests/fixtures/bills/`（版本化脱敏真实结构测试夹具：微信 `.xlsx`、微信 `.csv`、支付宝 GB18030/UTF-8-SIG `.csv`、含人工真值标注的 `labeled_benchmark` 夹具）
  * `backend/tests/test_t003.py`（覆盖全部 `AC-IMP-01` ~ `AC-IMP-08`）

## 3. 本期明确不做（Out of Scope）
* 不修改 `0001_initial.py` 数据库迁移文件。
* 不引入用户正则规则、异步任务队列（Celery/Redis）或外部大模型依赖。
* 不动 `frontend/`、`deploy/`、`.collab/design/`、`.collab/decisions/`、`.collab/state.json`。

## 4. 验收与自检命令
在 PostgreSQL 16 上跑通 `python -m pytest -q`（`test_t001.py` + `test_t002.py` + `test_t003.py` 全部通过），必须覆盖：
1. **双平台与格式（AC-IMP-01, AC-IMP-02）**：微信 `.xlsx`（含 Excel 原生日期）与 `.csv`、支付宝 GB18030 & UTF-8-SIG `.csv`（含顶部说明、尾部 `---` 注释、单号 `\t`、`¥`/千分位逗号、列序变化）；缺必需列报 `400 MISSING_REQUIRED_COLUMNS`，金额超两位小数报 `400 INVALID_AMOUNT_PRECISION`。
2. **边界判定与退款持久化（AC-IMP-03）**：交易关闭/支付失败入库 = 0；提现/零钱通/余额宝/花呗信用卡还款 100% 为 `TRANSFER`；原消费行保留 `EXPENSE`，同批次与跨批次退款 100% 为 `REFUND` 且正确持久化 `parent_external_tx_id`、`refund_of_transaction_id`、`refund_target_type='EXPENSE'`、`import_staging_id`。
3. **单边/双边映射记忆与余额联动（AC-IMP-04）**：普通支付方式映射与 `TRANSFER` 双边映射记住后，二次导入自动回填；入库后各账户余额误差 0 分。
4. **跨文件幂等与部分退款不误伤（AC-IMP-05）**：同文件重复提交 2 次，第 2 次新增 = 0、跳过 = 第 1 次入库数；同订单 2 笔部分退款均成功入库，打乱文件行顺序再次上传仍 100% 识别跳过；同文件碰撞行标 `id_collision = true` 进待确认。
5. **四级归类与可复现准确率（AC-IMP-06）**：脱敏标注夹具按 `auto_correct / (all_expense_income - personal_qr_no_desc)` 计算准确率 **>= 85%**；无商品说明个人扫码 100% 置顶 `UNCONFIRMED`；人工记住商户分类后再导入命中率 100%。
6. **整批撤销与防篡改（AC-IMP-07）**：未修改批次撤销后流水全删、账户余额 0 分误差回退；手动修改或删除批次中任意一条流水后再撤销返回 `409 BATCH_MUTATED` 且列明冲突 ID，批次保持 `COMMITTED` 零部分删除。
7. **权威校验与资源限流（AC-IMP-08）**：`commit` 传跨用户/归档/缺字段/错分类方向行报 `422 IMPORT_VALIDATION_FAILED` 整批零写入；超 10 MB 报 `413 FILE_TOO_LARGE`、超 10,000 行报 `422 TOO_MANY_ROWS`、超 300,000 单元格报 `422 TOO_MANY_CELLS`、超 15s 报 `408 PARSE_TIMEOUT`（可单元测试注入短超时）、并发超 2 报 `429 TOO_MANY_CONCURRENT_IMPORTS`、过期预览报 `410 PREVIEW_EXPIRED`。
8. 完成后按 `AGENTS.md` 将执行报告写入 `.collab/tasks/T003/summary-manual-01.md`，最后一行输出 `STATUS: READY_FOR_ACCEPTANCE` 或 `STATUS: BLOCKED_BY_DESIGN`。
