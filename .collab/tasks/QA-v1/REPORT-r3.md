# QA-3 增量深度审查报告 — 极简记账 v1.0（652b9c2）

- 审查时间：2026-12-09 14:37 ~ 14:52（Asia/Shanghai）
- 审查对象：`652b9c2` 之上的补充边界、异常、并发、导入规模与 Android/部署检查
- 结论：**核心主流程仍通过，但发现 7 个新的可复现缺陷（1 个 P1、6 个 P2），另有 11 项 P3/加固建议。**
- 源码改动：无。仅新增测试脚本、夹具与证据；未执行 git commit/push。

> 本报告中的 r3 缺陷是 r2 三个缺陷之外的新发现。r2 的 159/159 UI、443/443 API、67/67 一致性结果仍然成立，回归不因这些边界问题而改变；但这些边界问题建议在正式发布前修复。

---

## 1. 新增缺陷总表

| ID | 严重度 | 问题 | 影响 |
| :--- | :--- | :--- | :--- |
| **R3-01** | **P1** | 5,000 行合法账单提交返回 500（PostgreSQL 参数上限） | 宣称支持 10,000 行，但约 3,850 行以上就无法入库；批次停留在 PREVIEW |
| **R3-02** | **P2** | 整批撤销不检测备注/商户/退款关联的手工修改 | 只改备注后撤销仍成功，删除用户手工修改的流水，违反 AC-IMP-07 |
| **R3-03** | **P2** | 归档账户仍被支付方式/转账映射自动回填 | 预览看起来可提交，提交 422；归档账户后账单无法直接导入 |
| **R3-04** | **P2** | 退款回溯仍建议已归档分类 | 归档原支出分类后，历史退款预览建议归档分类，提交 422 |
| **R3-05** | **P2** | 月度复盘环形图在“空月份往返”后永久空白 | 访问无数据月份再返回有数据月份，分类环图不再渲染 |
| **R3-06** | **P2** | 保存成功后账户刷新失败，重试生成重复流水 | 一次用户操作产生两条财务流水 |
| **R3-07** | **P2** | Android Debug APK 实际不允许 HTTP 10.0.2.2/局域网 | README/AC 的 Debug 调试流程不可用；只允许 HTTPS |
| R3-08 | P3 | 超长账单字段导致预览 500 | 商户 200 字符、商品 300 字符、交易号 200 字符等直接 500，无行级错误 |
| R3-09 | P3 | D-04 遗留：归档父分类的子分类在编辑页显示空白 | 分类选择器无选中项、无“保留历史分类”提示；保存不丢分类 |
| R3-10 | P3 | 流水列表固定 100 条、下钻固定 200 条，无分页 | 单月/单分类超过上限的历史流水无法从列表看到 |
| R3-11 | P3 | 账户/分类删除无确认；账户弹窗错误被遮罩挡住 | 误删风险；重名/余额格式错误时用户看不到提示 |
| R3-12 | P3 | `?redirect=//example.com` 进入空白页；未知路由无兜底 | 构造链接或拼写错误时空白主区域；同源，不构成开放重定向 |
| R3-13 | P3 | 安全加固缺口 | 登录无限流、Nginx 无安全头、备份未加密、Android allowBackup、JWT 无吊销 |
| R3-14 | P3 | Alembic 模型/迁移漂移 | `alembic check` 非零（48 条 Detected），CI 迁移检查会失败 |
| R3-15 | P3 | 导入预览资源/并发模型 | 同步解析阻塞事件循环、PREVIEW 批次无上限、429 计数为进程内 |
| R3-16 | P3 | 超过 BIGINT 的金额/期初余额返回 500 | 极端输入未做上限校验，返回 500 而非 422 |
| R3-17 | P3 | 等额部分退款 + 相同商户单号被标记碰撞，无法导入 | 合法的两笔 5.00 退款都无法提交 |
| R3-18 | P3 | 前端体积/构建上下文/可访问性 | 主包 1.34MB、构建上下文 227MB、`user-scalable=no` |

---

## 2. P1 / P2 详情

### R3-01（P1）5,000 行合法账单提交 500：PostgreSQL 65535 参数上限

**复现**

1. 生成 5,000 行合法微信 CSV（唯一交易单号，支出 1.00，支付方式已映射）。
2. `POST /imports/preview`：200，有效 5,000 行，耗时约 1.4s。
3. 全部行指定有效账户/分类后 `POST /imports/{id}/commit`：**500**，耗时约 14.7s。

**错误**

```
psycopg.OperationalError: sending query and params failed:
number of parameters must be between 0 and 65535
```

**原因**

`backend/app/services/import_service.py:303-307` 把整批行拼成一条多值 INSERT：

```python
statement = pg_insert(Transaction).values(rows).on_conflict_do_nothing().returning(...)
```

每行 `_build_values` 有 17 个绑定参数，`65535 / 17 ≈ 3855` 行即触顶。AC-IMP-08 声明上限 10,000 行，实际约 3,855 行以上全部失败；批次保留 PREVIEW，未写入任何流水（原子性未被破坏）。

**影响**

- 大账单无法导入，属于宣称能力内的功能失败。
- 5,000 行仅校验就耗时约 14.7s，10,000 行可能超过 nginx `proxy_read_timeout 30s` 和前端 30s 超时。
- 失败返回 500，用户看不到“行数过大/内部错误”的明确提示。

**修复建议**

- `_insert_transactions` 按 500~1000 行分块执行，再合并返回结果；两遍（普通 + 退款）都需分块。
- 如需更高吞吐，使用 `COPY` 或 `execute_values`。
- 补充 5,000/10,000 行提交回归用例；确认 10,000 行在 nginx 30s 内可完成（必要时调大超时或异步化）。

**证据**：`evidence-r3/logs/.qa_large_test2.log`、`raw_error_causes.txt`

---

### R3-02（P2）整批撤销漏检备注/商户/退款关联修改

**复现**

1. 导入 2026-05 两行账单并提交。
2. 只修改其中一条的 `note`（`PUT /transactions/{id}`，金额/账户/分类/时间均不变）。
3. 执行 `POST /imports/{id}/rollback`。

**结果**

```
rollback 200 {"batch_id":32,"status":"ROLLED_BACK","deleted_rows":2}
rows after 0
```

本应返回 `409 BATCH_MUTATED`，却删除全部 2 条（含被手工改过备注的流水）。

**原因**

`backend/app/parsers/base.py:440-457` 的 `hash_row` 只包含：

```
tx_type, amount_cents, account_id, to_account_id, category_id, occurred_at
```

没有 `merchant`、`note`、`refund_of_transaction_id`。`import_service.py:446-458` 的 `_mutated_ids` 因此无法发现这些字段的修改。

**影响**

- 违反 AC-IMP-07“修改或删除批次中任意一条流水后撤销应 409”的验收标准。
- 用户手工补充的商户/备注会在撤销时无提示丢失（金额和余额不出错，但数据丢失）。
- 修改退款的“原支出关联”同样不会被检测。

**修复建议**

- 在 `hash_row`/fingerprint 中加入 `merchant`、`note`、`refund_of_transaction_id`，或存一份完整快照比较。
- 增加“仅改备注/商户/退款关联后撤销应 409”的回归用例。

**证据**：`evidence-r3/logs/.qa_note_rollback_test.log`

---

### R3-03（P2）归档账户仍被支付方式/转账映射自动回填

**复现**

1. 归档「微信零钱」账户（支付方式映射仍存在）。
2. 上传支付方式为「微信零钱」的微信账单。
3. 预览行的 `suggested_account_id` 仍等于已归档账户 id。
4. 直接提交 → `422 IMPORT_VALIDATION_FAILED`，detail `ARCHIVED`。

**原因**

`backend/app/services/categorizer.py:167-180` 加载全部 `payment_account_mappings`，没有与 `accounts.is_archived` 关联；`:234-246`、`:267` 直接回填映射账户。转账映射的 `from_account_id`/`to_account_id` 同样未校验归档状态。

**影响**

- 归档账户后，历史支付方式的新账单无法直接导入；用户必须逐行重新选账户。
- UI 的账户下拉只列启用账户，行状态却带着已归档 id，显示为空白/不匹配，容易误判“已就绪”。

**修复建议**

- 构建映射时 join `Account`，只保留 `is_archived = false` 的账户；转账双边都检查。
- 对归档映射按“未映射”处理，加入 `unmapped_pay_methods` 提示用户重新选择。
- 归档账户时可选清理/标记相关映射。

**证据**：`evidence-r3/logs/.qa_archive_edges_final.json` / `.log`

---

### R3-04（P2）退款回溯仍建议已归档分类

**复现**

1. 找到已导入原支出（`FINAL001`，分类「餐饮美食 / 午餐」）。
2. 归档该二级分类。
3. 上传同交易单号的退款行（收入/退款）。
4. 预览 `match_source = REFUND_TRACE`，`suggested_category_id` 仍指向已归档分类。
5. 直接提交 → `422 ARCHIVED`。

**原因**

`categorizer.py:243-258` 的退款回溯分支直接 `row.suggested_category_id = existing.category_id`，没有使用已过滤的 `category_by_id` 判断归档状态。

**影响**

- 归档旧分类后，历史订单退款无法直接导入；用户必须手动改分类。
- 与 D-02（普通归类已修复）属于同一类问题，但退款轨迹分支未覆盖。

**修复建议**

- 回溯时检查分类及其父级是否启用；若已归档，保留 `suggested_refund_of_id`（关联原支出）但把 `suggested_category_id` 置空并标记 `UNCONFIRMED`，让用户选择有效分类。
- 或允许退款引用历史归档分类（需同步调整提交校验，且要有明确产品决策）。

**证据**：`evidence-r3/logs/.qa_archive_edges_final.json` / `.log`

---

### R3-05（P2）空月份往返后环形图永久空白

**复现**

1. 桌面端进入 2026-12（有分类净支出），环形图 canvas 正常。
2. 月份切到 2027-03（无数据），显示“本月暂无正净支出分类数据”。
3. 切回 2026-12：KPI 和分类清单恢复，但环形图卡片内 **canvas 数量为 0**，图表空白。

**原因**

`frontend/src/pages/DashboardPage.vue:70-77` 只在 `!pieChart` 时初始化；`v-if="positiveCategories.length === 0"` / `v-else`（`:295-298`）会把 `ref="pieChartEl"` 的 div 移除再重建，但 `pieChart` 仍持有已卸载 DOM 的 ECharts 实例，后续 `setOption` 作用在旧 DOM 上。

**影响**

- 图表数据丢失（页面上的分类清单仍在，后端统计正确）；需要刷新页面才能恢复。
- 属于视觉/复盘功能缺陷，不影响账目。

**修复建议**

- 在 `renderCharts` 中判断 `pieChart.getDom() !== pieChartEl.value`，先 `dispose` 再 `init`；或在空数据时 `pieChart.dispose(); pieChart = null`。
- 也可以保持容器常驻，用遮罩显示空状态，避免 DOM 被替换。

**证据**：`evidence-r3/logs/.qa_pie_test.log`、`screenshots/.qa_pie_after_empty.png`

---

### R3-06（P2）保存成功后账户刷新失败，重试产生重复流水

**复现**

1. 在“记一笔”填写金额 11.11、商户“重试重复测试”。
2. 拦截 `GET /api/v1/accounts?include_archived=false`（提交后的余额刷新）使其失败。
3. 点击保存：POST 成功，但页面提示网络错误，表单保留。
4. 恢复网络，再次点击保存。
5. API 查到同商户两条 11.11 流水。

**原因**

`frontend/src/pages/RecordPage.vue:149-157`：

```ts
const idemKey = idempotency.getKey(JSON.stringify(payload));
await apiRequest(... POST ...);
idempotency.reset();               // ← POST 成功就重置
await accountsStore.fetchAccounts(false);  // ← 若这里失败，catch 显示“保存失败”
```

POST 已成功，但 `idempotency.reset()` 提前清除了幂等键；用户重试时生成新 key，后端创建第二条流水。

**影响**

- 一次记账产生两条财务流水；用户以为第一次失败，实际已扣款/入账。
- 只在“POST 成功 + 后续刷新失败”的小窗口触发，但网络抖动/401/代理异常都可能触发。

**修复建议**

- 把 `idempotency.reset()` 放到 `router.replace` 之后（或直接移除；同一 payload 重试应复用旧 key，payload 变化时 tracker 会自动换 key）。
- 更稳妥：POST 成功后把账户刷新当作非关键步骤 `try/catch`，失败也提示成功并跳转，避免用户重复提交。
- 增加“POST 后刷新失败再重试”的回归用例。

**证据**：`evidence-r3/logs/.qa_duplicate_test.log`

---

### R3-07（P2）Android Debug APK 实际不能使用 HTTP 10.0.2.2/局域网

**复现**

1. 构建生产资源（`npm run build`）并通过 `vite preview` 打开登录页。
2. 展开“配置服务器地址”，填 `http://10.0.2.2:8000`，提交。
3. 前端立即提示：`生产环境仅允许 https:// 服务器地址`。

**原因**

- `frontend/src/api/client.ts:29-42`：`validateServerUrl` 的 `allowCleartextDev` 默认是 `import.meta.env.DEV`。APK 用 `npm run build` 打包，`DEV` 恒为 false，即使 `./gradlew assembleDebug` 也一样。
- 因此 `README.md:49` 的“Debug APK（允许 10.0.2.2 与局域网 HTTP 调试）”与实际不符。
- 另外 `capacitor.config.ts:8` 使用 `androidScheme: "https"`，即使放开校验，HTTPS WebView 向 `http://10.0.2.2` 发请求还会被 mixed content 策略拦截；服务端 CORS 默认也没有 `http://localhost`。

**影响**

- 安卓模拟器/局域网 HTTP 调试流程不可用；Debug 构建也只能连 HTTPS 域名。
- 不是生产安全问题（生产强制 HTTPS 是正确方向），但 Debug 开发体验与文档/AC-AND-01 不一致。

**修复建议**

- 增加构建期开关（如 `VITE_ALLOW_CLEARTEXT=true`）仅用于 debug 构建，或在 `import.meta.env.MODE === 'development'` 时放开；不要让生产资源默认允许 HTTP。
- Debug 下把 `androidScheme` 设为 `http`（或使用 Capacitor `server.url`），并把 `http://localhost` 加入开发 CORS 白名单。
- 更新 README/验收标准，明确“Debug 也需要 HTTPS 域名”或明确如何开启 HTTP 调试。

**证据**：`evidence-r3/logs/.qa_validate_http.log`

---

## 3. P3 详情（按优先级）

### R3-08 超长账单字段导致预览 500

- 复现：商户 200 字符、商品 300 字符、交易类型 100 字符、支付方式 150 字符、交易单号 200 字符，5 个用例全部 `POST /imports/preview` 500。
- 错误：`psycopg.errors.StringDataRightTruncation`，例如 `value too long for type character varying(128)` / `varying(160)`。
- 原因：解析器生成任意长度字符串，`ImportStagingRow`/`Transaction` 列限长（merchant 128、item_desc 255、raw_tx_kind 64、raw_pay_method 128、external_tx_id 160），插入前无校验。
- 建议：解析阶段做长度校验/截断，返回 422 `FIELD_TOO_LONG` 并带 row_index/field；不要用 500。若截断，需保证 external_tx_id 不因截断碰撞。
- 证据：`evidence-r3/logs/.qa_longfield_test.log`、`raw_error_causes.txt`

### R3-09 D-04 遗留：归档父分类的子分类编辑显示空白（沿用 r2 结论）

- 位置：`backend/app/services/ledger.py:318`；`frontend/src/pages/RecordPage.vue:210`。
- 复现：编辑「人情往来 / 聚会」（父级归档，子级启用）→ 无“保留历史分类”提示，分类选择器无选中项；保存后备注变化、category_id 仍为 36。
- 建议：序列化时 `category_is_archived = category.is_archived or category_l1.is_archived`。
- 证据：`../evidence-r2/logs/archived_parent_edit.log`

### R3-10 流水列表/下钻截断，无分页

- `TransactionsPage.vue:74` 固定 `page_size=100` 且只取 page 1；`DashboardPage.vue:137` 下钻固定 200。
- 影响：单月超过 100 条时，较早流水在列表中不可见/不可编辑；下钻超过 200 条时明细不完整，但页面仍显示“共 N 笔”。
- 建议：增加分页/“加载更多”，或在标题显示“仅显示最近 100 条”并允许翻页。

### R3-11 删除无确认 + 账户弹窗错误不可见

- `AccountsPage.vue:191-198` 点击“删除”直接调用 API；`CategoriesPage.vue:99-107` 同样无确认。
- 账户新增/编辑弹窗的错误 `errorMessage` 显示在页面顶部，被 `fixed inset-0 z-50 bg-black/40` 遮罩覆盖；重名/期初格式错误时用户看不到提示，弹窗也不会关闭。
- 建议：删除前确认；把错误提示放进弹窗内；空名称时给出明确提示而不是静默返回。

### R3-12 `?redirect=//...` 空白页 / 无兜底路由

- `LoginPage.vue:34-35` 只校验 `redirect.startsWith("/")`，`//example.com` 通过；登录后路由到同源 `//example.com`，无匹配路由，主区域空白（侧边栏仍在）。未发生跨域跳转，不构成开放重定向。
- 建议：只允许已知内部路径（或 `router.resolve` 后检查 path），拒绝 `//`、`\`、`..`；增加 404/NotFound 路由。

### R3-13 安全加固缺口

- `/auth/login` 无限流/锁定；公网自托管可被暴力尝试。
- `deploy/nginx.conf` 无 HSTS、CSP、X-Content-Type-Options、Referrer-Policy、`server_tokens off`。
- 备份 `pg_dump` 仅 gzip，未加密；备份文件含全部财务数据。
- Android `android:allowBackup="true"`（`AndroidManifest.xml:5`），Preferences 中的 Token 可能被系统云备份。
- Token 存在 localStorage（Web）/Preferences（Android）；JWT 30 天且无吊销，退出登录只清本地。
- 建议：网关限流、补安全头、备份加密/权限、`allowBackup=false` 或排除认证数据、考虑短期 Token/刷新机制。

### R3-14 Alembic 模型/迁移漂移

- `alembic check` 输出 **48 条 Detected**，非零退出。
- 典型差异：`idempotency_keys.response_body` 模型 `JSON` vs 数据库 `JSONB`；`idx_transactions_user_time` 模型无 `DESC`、数据库有；`import_batches` 索引列差异；`transactions` 缺少模型侧到 `import_staging_rows` 的 FK；大量约束名从数据库自动名变为模型命名。
- 影响：运行时暂未出错，但未来 `alembic revision --autogenerate` 会生成噪声/潜在破坏性迁移，CI 的 `alembic check` 无法通过。
- 建议：统一模型与迁移（类型、索引表达式、FK、命名约定），或配置 Alembic `include_object`/命名约定忽略纯命名差异；把 `alembic check` 纳入 CI。
- 证据：`evidence-r3/logs/.qa_alembic_check.log`

### R3-15 导入预览资源/并发模型

- `preview_import` 在 `async def post_preview` 中同步执行（`import_service.py:169-199`），5,000 行预览约 1.4s 会阻塞同一 worker 的其他请求；10,000 行更久。
- `_ACTIVE_PREVIEWS` 是进程内字典（`:61-75`），多 worker/多副本下 429 计数不共享，AC-IMP-08 的并发限制只在单进程成立。
- 预览批次没有每用户总量上限，只有 24h TTL；用户可以反复创建 PREVIEW（每次最多 10,000 行 staging），造成数据库膨胀。
- 上传体在 10MB 校验前被 `await request.body()` 整体读入内存（`routers/imports.py:74-85`）；nginx 12MB 可挡，但直连 API 时无保护。
- 建议：`run_in_threadpool` 解析、Redis/DB 共享限流、每用户预览数上限、先校验 Content-Length/流式读取。

### R3-16 超大金额/期初余额返回 500

- `amount_cents = 2**63` → 500；`initial_balance_cents = 2**63` → 500；`2**63-1` 被接受。
- 原因：Pydantic 只校验 `gt=0`，无 BIGINT 上限/业务上限；数据库溢出异常变成 500。
- 建议：增加合理上限（如 ≤ 10^15 分）并返回 422；账本金额上限应明确。
- 证据：`evidence-r3/logs/.qa_overflow_test.log`

### R3-17 等额部分退款 + 相同商户单号无法导入

- 两笔 5.00 退款、同一原交易单号、同一商户单号，只是时间不同；`make_external_ids` 使用 `REFUND:{tx_no}:{merchant_order_no}:{amount}`，不含时间，两行 external_id 相同，`collision_count=2`，均无法提交。
- 影响：合法的等额分批退款被当作碰撞；只能手工取消勾选，但两行都带 `id_collision`，实际上无法入库。
- 建议：退款 external id 始终包含 `occurred_at`（秒级）或稳定的退款序号；保持跨文件重传稳定。
- 证据：`evidence-r3/logs/.qa_equal_refund_test2.log`

### R3-18 工程/性能/可访问性

- 前端主包 1,339.79 kB（gzip 449.77 kB），无代码分割；首屏加载偏重。
- 无 `.dockerignore`，前端 Docker 构建上下文 227.2 MB（会把 `node_modules`/`dist`/`android` 带入 builder）。
- `index.html` 设置 `maximum-scale=1.0, user-scalable=no`，禁用缩放，不利于可访问性。
- 导入批次历史无分页；`list_import_batches` 返回全部。
- 建议：路由级懒加载/手动 chunk；补 `.dockerignore`；保留用户缩放；批次历史分页。

---

## 4. 已复核通过的部分（无新增回归）

| 项目 | 结果 |
| :--- | :--- |
| 后端 pytest | 37/37 |
| 前端 vitest | 10/10 |
| 前端 typecheck/build | 通过 |
| API E2E | 443/443 |
| UI E2E | 159/159 |
| 最终一致性审计 | 67/67 |
| D-01 / D-02 / D-03 定向复核 | 全部通过 |
| 备份/隔离恢复/Compose/nginx | 通过（r2 重新构建验证） |
| 趋势跨年（2026-01 / 2025-01，6/12 个月） | 正确 |
| 四种流水类型 `GET /transactions/{id}` | 200，单选/跨用户 404 正确 |
| Android Debug/Release network_security_config | Debug cleartext=true、Release false，配置本身正确 |

本次额外测试产生的临时账单预览/批次已清理；无 PREVIEW 批次残留，账户/分类归档状态已恢复，测试总额 51 条，余额恒等式仍成立。

---

## 5. 发布建议（按优先级）

1. **发布前必须修复**：R3-01（大账单 500）、R3-02（撤销漏检备注/商户，违反 AC-IMP-07）、R3-06（重复流水）。
2. **强烈建议修复**：R3-03 / R3-04（归档映射/退款分类导致导入 422）、R3-05（环形图空白）、R3-07（Android Debug HTTP 流程）。
3. **建议下一轮**：R3-08 ~ R3-18（健壮性、UX、安全、迁移、性能）。
4. 当前账务数据正确性未发现错账；上述问题主要是“大账单不可用、部分编辑不被检测、边界 UI/导入体验、开发调试与工程卫生”。

---

## 6. 证据索引

`.collab/tasks/QA-v1/evidence-r3/`：

- `logs/.qa_large_test2.log` + `logs/raw_error_causes.txt`：R3-01/R3-08
- `logs/.qa_note_rollback_test.log`：R3-02
- `logs/.qa_archive_edges_final.json` / `.log`：R3-03/R3-04
- `logs/.qa_pie_test.log` + `screenshots/.qa_pie_after_empty.png`：R3-05
- `logs/.qa_duplicate_test.log`：R3-06
- `logs/.qa_validate_http.log`：R3-07
- `logs/.qa_longfield_test.log`：R3-08
- `logs/.qa_trend_test.log`：趋势跨年通过
- `logs/.qa_overflow_test.log`：R3-16
- `logs/.qa_equal_refund_test2.log`：R3-17
- `logs/.qa_state_check.log`：测试后状态
- `logs/.qa_alembic_check.log`：R3-14
- `scripts/`：对应复现脚本

> r2 的 D-04 证据在 `../evidence-r2/logs/archived_parent_edit.log`。
