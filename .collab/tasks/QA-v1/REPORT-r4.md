# QA-4 R3 修复复核报告 — 极简记账 v1.0（5b64b00）

- 复核时间：2026-12-09 14:56 ~ 15:10（Asia/Shanghai）
- 复核对象：`5b64b00 fix: resolve QA R3-01..R3-12 and add .dockerignore`
- 结论：**大部分修复有效，主流程回归通过；但发现 1 个升级回归 P1、2 个 P2 残留、4 个 P3 新问题，另有 R3-13~R3-17/R3-18 部分未处理。**
- 源码改动：无；仅新增复核脚本和证据。

---

## 1. 复核结果总览

| 套件 | 结果 |
| :--- | :--- |
| 后端 pytest | **37 / 37** |
| 前端 vitest | **10 / 10** |
| 前端 typecheck / build | **通过** |
| API E2E | **443 / 443** |
| UI E2E | **159 / 159** |
| 最终一致性审计 | **66 / 66** |
| Docker 镜像构建（backend/frontend） | **通过** |
| R3-01 大账单 5k/10k | **API 通过**（5k 12.4s、10k 25.1s）；UI 回滚仍有超时风险 |
| R3-02 备注修改后撤销 | **新批次通过**；**旧批次 409 回归** |
| R3-03/R3-04 归档映射/退款分类 | **通过**（6/6 定向用例） |
| R3-05 环形图 | **通过**（空月份往返后 pie canvas 恢复） |
| R3-06 重复流水主场景 | **通过**（拦截刷新后只写 1 条并跳转） |
| R3-07 Android HTTP | **部分修复**（默认构建仍拒绝 HTTP） |
| R3-09 / R3-12 | **通过** |
| R3-10 分页 | 分页器可用；**筛选未重置页码**（新 P3） |
| R3-11 删除确认 | 账户已确认；**分类仍无确认**（残留 P3） |
| R3-08 超长字段 | 500 已消除；**截断引入重复 ID 静默跳过**（新 P3） |
| R3-18 `.dockerignore` | 文件已加，但**位置对 frontend/backend build context 无效**（新 P3） |

---

## 2. R3 逐项关闭情况

### R3-01（大账单）— API 已修复，UI 回滚仍有超时风险

实测：

| 行数 | 预览 | 提交 | 撤销 |
| :--- | :--- | :--- | :--- |
| 5,000 | 200 / 1.26s | 200 / 12.42s，5,000 条 | 200 / 3.43s |
| 10,000 | 200 / 2.47s | 200 / 25.14s，10,000 条 | 200 / 18.20s |

分块 INSERT 有效，PostgreSQL 65,535 参数上限已避开。

**但**：

- `ImportsPage.vue:282-290` 的 `confirmRollback` 没有传 `timeoutMs`，使用 `apiRequest` 默认 **15s**（`client.ts:83`）。10,000 行撤销实测后端 **18.2s**，前端会在 15s 主动 abort，用户看到失败；重试时批次已撤销，返回 409。
- 10,000 行提交 25.1s，距离前端/nginx **30s** 超时很近；慢机器或 10,000 行以上可能超时。
- 建议：撤销/提交显式 `timeoutMs: 60000`，必要时调大 nginx `proxy_read_timeout`；对大撤销做异步任务或进度提示。

**证据**：`evidence-r4/logs/.qa2_large_commit.log`

### R3-02（撤销漏检备注/商户）— 新批次已修复，但旧批次发生升级回归

**新批次通过**：

```text
commit 200
edit note 200
rollback after note edit 409 BATCH_MUTATED (mutated_transaction_ids=[15497])
edit back 200
rollback after revert 200 deleted_rows=2
```

**旧批次回归（P1）**：

- 对升级前已提交的批次（batch 8，`small_commit.csv`，2 条）执行 rollback：

```text
status 409
BATCH_MUTATED detail: expected_rows=2, actual_rows=2, mutated_transaction_ids=[71,72]
```

- 直接对旧流水计算哈希也确认：`stored_eq_old=True`，`stored_eq_new=False`。
- 原因：`hash_row` 新增了 merchant/note/refund_of 字段，但数据库里旧批次的 `import_fingerprint` 仍是用旧算法生成的；`_mutated_ids` 用新算法比较，必然不相等。没有迁移/兼容逻辑。

**影响**：升级到 `5b64b00` 后，**所有升级前已提交的导入批次都无法整批撤销**（会误报 409）。新导入批次正常。

**修复建议**：

- 在 `_mutated_ids` 中同时接受旧版哈希（用旧字段重算）和新版哈希；或给 `import_fingerprint` 加版本前缀/列。
- 或写数据迁移，根据 merchant/note/refund_of 重新计算旧批次 fingerprint（需处理历史数据缺失字段）。
- 增加“旧版指纹批次可撤销”的回归用例。
- 位置：`backend/app/parsers/base.py:440-463`、`backend/app/services/import_service.py:468-482`。

**证据**：`evidence-r4/logs/.qa2_legacy_rollback.log`、`.qa_legacy_hash.log`

### R3-03 / R3-04（归档账户/分类）— 已修复

定向用例 6/6：

- 归档微信零钱后，支付方式映射不再回填，`suggested_account_id = null`，并出现在 `unmapped_pay_methods`；
- 退款回溯到归档分类时，`suggested_category_id = null`、`match_source = UNCONFIRMED`，且 `parent_external_tx_id = PAY:FINAL001` 仍保留；
- 手动选择有效分类后可正常入库并撤销。

**证据**：`evidence-r4/logs/.qa2_archive_fix_clean.json` / `.log`

### R3-05（环形图）— 已修复

- 2026-12（2 canvas）→ 2027-03（空月份，2 canvas 但饼图隐藏）→ 回 2026-12（饼图 canvas 恢复为 1，分类清单正常）。
- `v-show` 保持 DOM，ECharts 实例不再绑定已卸载 DOM。

**证据**：`evidence-r4/logs/.qa2_pie_test.log`

### R3-06（重复流水）— 主场景已修复

- 拦截 `GET /accounts` 后保存：POST 成功，页面仍跳转 `/transactions`，API 只有 **1 条** 11.11 流水；没有出现第二次提交。
- `accountsStore.fetchAccounts` 已包在独立 `try/catch`，不会再让保存看起来失败。
- 仍残留一个理论窗口：`idempotency.reset()` 仍在 `router.replace` 之前；若导航本身失败（极少见），重试仍可能重复。建议把 reset 移到导航完成之后或去掉。

**证据**：`evidence-r4/logs/.qa2_duplicate_test.log`

### R3-07（Android 本地 HTTP）— 部分修复

- 新增 `VITE_ALLOW_CLEARTEXT_HTTP=true` 后，生产资源对 `http://10.0.2.2:8000` 的校验通过（随后是网络连接失败，而不是“仅允许 https”）。
- **默认构建仍拒绝**：不设置该变量时，生产 preview 仍提示“生产环境仅允许 https:// 服务器地址”。
- README 仍写着 Debug APK 允许 10.0.2.2/局域网，但没有说明必须设置 `VITE_ALLOW_CLEARTEXT_HTTP=true`；也没有 build 脚本自动设置。
- `capacitor.config.ts` 仍为 `androidScheme: "https"`；即使前端放行 HTTP，HTTPS WebView 请求 HTTP API 仍会受 mixed-content 限制；CORS 默认也没有 `http://localhost`。
- 建议：增加 debug 专用 build 脚本设置该变量，debug 下使用 `androidScheme: "http"` 或 Capacitor `server.url`，同步 README 与 CORS；Release 继续强制 HTTPS。

**证据**：`evidence-r4/logs/.qa2_validate_http_default.log`、`.qa2_validate_http_flag.log`

### R3-08（超长字段）— 500 已消除，但截断带来新风险

- 五类超长字段（商户 200、商品 300、类型 100、支付方式 150、交易号 200）现在均返回 200，不再 500。
- 但采用静默截断：
  - merchant → 128；
  - item_desc → 255；
  - raw_tx_kind → 64；
  - raw_pay_method → 128；
  - external_tx_id → 160。
- **新问题**：两个 200 字符交易号仅前 160 字符不同、后 40 字符不同，预览 2 行均合法，提交结果 `imported_rows=1, skipped_rows=1`，没有 collision/错误提示——第二条被静默丢弃。
- 建议：对超长 external_tx_id 使用完整哈希（`HASH:<sha256>`）而不是截断；或对截断后碰撞明确返回 `422 ID_COLLISION`；对 merchant/note 截断给出可见提示。

**证据**：`evidence-r4/logs/.qa2_longfield_test.log`

### R3-09（D-04 归档父分类编辑）— 已修复

- 编辑「人情往来 / 聚会」：页面显示“当前保留历史分类：人情往来 / 聚会 (已停用)”，金额 66.00、商户老盛昌正确。
- 保存后分类仍保留，未再出现空白选择器。

**证据**：`evidence-r4/logs/.qa2_d04_test.log`

### R3-10（分页）— 分页器可用，但筛选存在新 bug

- 93 条 12 月流水：第 1 页 50 行，第 2 页 43 行，`1 / 2`、`2 / 2` 正常。
- **新 P3**：在第 2 页选择“退款”并点“筛选”后，页码仍为 2，结果只有 4 条（第 1 页），表格为空并显示“当前筛选条件下暂无流水”；页码控件也消失了。
- 原因：筛选按钮直接调用 `fetchData()`，没有把 `page` 重置为 1，也没有按 total 夹取页码。
- 建议：筛选条件变化时 `page=1`；`fetchData` 内按 `Math.ceil(total/pageSize)` 夹取 page。

**证据**：`evidence-r4/logs/.qa2_pagination_test.log`

### R3-11（删除确认）— 账户修复，分类仍缺失

- 账户：删除弹 `window.confirm`；取消保留、确认删除；重名错误现在显示在弹窗内（`资源已存在`）。
- 分类：`CategoriesPage.vue:99-107` 仍未加确认；测试中点击删除后 `dialog=null`，分类立即消失。
- 另：账户/分类名称为空时仍静默 return，无提示（低优先级）。
- 建议：给分类删除加同样的确认；空名称设置 `modalError`。

**证据**：`evidence-r4/logs/.qa2_delete_test.log`

### R3-12（重定向/404）— 已修复

- `?redirect=//example.com` 登录后进入 `/dashboard`，主区域正常渲染。
- `/not-a-real-page` 重定向到 `/dashboard`。
- 未发生跨域跳转。

**证据**：`evidence-r4/logs/.qa2_redirect_test.log`

### R3-18（`.dockerignore`）— 位置无效

- 新增的是**仓库根目录** `.dockerignore`；但 `deploy/docker-compose.yml` 的 build context 是 `../frontend` 和 `../backend`。Docker 只读取 **context 根目录**的 `.dockerignore`，因此根文件对这两个构建不生效。
- `frontend/.dockerignore`、`backend/.dockerignore` 均不存在；前端 context 仍约 227.2 MB（含 `node_modules`/`dist`/`android`）。
- 镜像仍能构建成功；这是构建性能/上下文卫生问题。
- 建议：在 `frontend/.dockerignore`、`backend/.dockerignore` 分别放置规则，或把 build context 改为仓库根并调整 Dockerfile COPY 路径。

---

## 3. 仍未处理的 R3 项

| 项 | 状态 |
| :--- | :--- |
| R3-13 安全加固（登录限流、安全头、备份加密、Android allowBackup、JWT 吊销） | 未在 5b64b00 中处理 |
| R3-14 Alembic 模型/迁移漂移 | 未处理；`alembic check` 仍非零 |
| R3-15 预览同步解析、PREVIEW 无上限、进程内 429 | 未处理 |
| R3-16 超大金额/期初 >BIGINT 返回 500 | 未处理 |
| R3-17 等额部分退款 + 相同商户单号碰撞 | 未处理 |
| R3-18 前端 1.34MB bundle、`user-scalable=no` | 未处理（仅添加了无效位置的 `.dockerignore`） |

---

## 4. 回归与部署

- API E2E 443/443；UI E2E 159/159；最终一致性 66/66；pytest 37/37；vitest 10/10；typecheck/build 通过。
- Docker 前后端镜像均成功构建。
- 本轮未重跑 Compose + 备份恢复；部署文件未在 5b64b00 中改变，r2 的 Compose/备份结果仍适用。

---

## 5. 建议修复顺序

1. **立即修复**：
   - **R4-01 / old-batch rollback regression**（P1）：否则升级后旧导入批次全部无法撤销。
   - **R4-02** 10k UI rollback timeout（P2）。
2. **发布前修复**：
   - R4-03 Android 默认 Debug 流程（P2，若需要本地 HTTP 调试）。
   - R4-04 筛选页码、R4-05 截断碰撞、R4-06 分类删除确认、R4-07 `.dockerignore` 位置（P3）。
3. **按 R3 遗留项继续**：R3-13~R3-17。

---

## 6. 证据索引

`.collab/tasks/QA-v1/evidence-r4/`：

- `logs/.qa2_legacy_rollback.log`、`.qa_legacy_hash.log`：旧批次 409 / 哈希差异
- `logs/.qa2_large_commit.log`：5k/10k 提交与撤销耗时
- `logs/.qa2_note_rollback.log`：新批次备注修改 409
- `logs/.qa2_archive_fix_clean.json` / `.log`：R3-03/R3-04 6/6
- `logs/.qa2_pie_test.log`：R3-05
- `logs/.qa2_duplicate_test.log`：R3-06
- `logs/.qa2_validate_http_default.log` / `_flag.log`：R3-07
- `logs/.qa2_d04_test.log`：R3-09
- `logs/.qa2_pagination_test.log`：R3-10 及筛选 bug
- `logs/.qa2_delete_test.log`：R3-11
- `logs/.qa2_redirect_test.log`：R3-12
- `logs/.qa2_longfield_test.log`：R3-08 截断/重复 ID
- `logs/api_e2e.json`、`ui_e2e.json`、`integrity.json`、`pytest_r4.log`、`vitest_r4.log`、`typecheck_r4.log`、`build_r4.log`
- `scripts/`：对应复现脚本
