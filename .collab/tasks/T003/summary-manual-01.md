# T003 执行报告

## 设计基线与执行范围

- 已读取 `AGENTS.md`、`.collab/state.json`、`.collab/design/current/VERSION.json`、`.collab/tasks/T003/task.md`，以及当前设计 `v4 / APPROVED` 下的 `TECH_SPEC.md` §4.1、§4.2、§4.3、`API_SPEC.md` §1.1、§6 和 `ACCEPTANCE_CRITERIA.md` 的 `AC-IMP-01` ~ `AC-IMP-08`。
- 施工范围限定为后端实现、T003 测试夹具、T003 测试和本执行报告。未修改 `0001_initial.py`、`frontend/`、`deploy/`、`.collab/design/`、`.collab/decisions/` 或 `.collab/state.json`，未执行 `git commit`、`git push`、`git reset --hard`、`git checkout --`、`git clean` 或 `git stash`。

## 实施内容

- 新增双平台物理隔离解析器。微信独立支持 `.csv` 与 `.xlsx`，支付宝独立支持 `.csv`。解析器支持动态表头、`utf-8-sig`/`gb18030` 解码、文本清洗、人民币符号与千分位金额、严格两位小数转分、Excel 原生日期/序列号/带时区字符串时间，以及交易关闭、支付失败、退款、内部划转和普通收支判定。
- 实现 10 MB 文件、10,000 行、300,000 单元格、15 秒解析截止时间和单用户最多 2 个进行中预览的限制。跨文件事件 ID 不使用文件行序，退款事件保留稳定父订单标识，同文件碰撞进入待确认状态。
- 实现四级确定性归类。管线按商户记忆、关键词纯子串规则、平台分类映射、待确认兜底执行。退款优先按高置信度原单回溯，普通支付方式映射和转账双边账户映射支持记忆与二次导入回填。
- 实现预览暂存、24 小时 TTL、放弃预览、服务端逐行权威校验、非退款 Pass 1 与退款 Pass 2 两阶段插入。提交使用 `ON CONFLICT DO NOTHING`，仅按实际插入行更新账户余额，并持久化 `refund_of_transaction_id`、`refund_target_type='EXPENSE'`、`import_staging_id` 和 `import_fingerprint`。
- 实现批次整批撤销。撤销按批次、流水、账户的确定性锁顺序执行，校验成员数量和指纹，发现手动修改或删除时返回 `409 BATCH_MUTATED`，保持批次为 `COMMITTED` 并避免部分删除。
- 补齐 T003 夹具和集成测试。覆盖缺必需列、超行数、超单元格、超时、超并发、归档对象、缺字段、分类方向、跨批次部分退款、文件重排幂等、标注夹具分类准确率、双平台编码和格式边界。

## 变更文件

- `backend/app/main.py`
- `backend/app/parsers/__init__.py`
- `backend/app/parsers/base.py`
- `backend/app/parsers/wechat.py`
- `backend/app/parsers/alipay.py`
- `backend/app/services/categorizer.py`
- `backend/app/services/import_service.py`
- `backend/app/schemas/imports.py`
- `backend/app/routers/imports.py`
- `backend/tests/fixtures/bills/wechat_v1.csv`
- `backend/tests/fixtures/bills/wechat_v1.xlsx`
- `backend/tests/fixtures/bills/alipay_v1_utf8.csv`
- `backend/tests/fixtures/bills/alipay_v1_gb18030.csv`
- `backend/tests/fixtures/bills/alipay_invalid_precision.csv`
- `backend/tests/fixtures/bills/labeled_benchmark.csv`
- `backend/tests/test_t003.py`
- `.collab/tasks/T003/summary-manual-01.md`

## 验证结果

- PostgreSQL 16 测试数据库：`127.0.0.1:15432/bookkeeping`。
- `python -m compileall -q backend/app backend/tests` 通过。
- 在 `backend/` 目录执行用户指定命令 `python -m pytest -q`，结果为：

```text
33 passed, 4 warnings in 8.62s
```

- 4 个警告来自现有 FastAPI `on_event` 弃用、Starlette TestClient/httpx 兼容提示和 Alembic `path_separator` 提示，不影响测试结果。

## 工程决策

- 当前环境未提供 `openpyxl` 和 `python-multipart`，因此采用标准库 ZIP/XML 读取 XLSX，并在导入路由中使用标准库解析 multipart，没有修改依赖配置。现有 PostgreSQL 16 集成测试已覆盖这些入口。

STATUS: READY_FOR_ACCEPTANCE
