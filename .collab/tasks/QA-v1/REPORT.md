# QA-1 全量测试报告 — 极简自托管记账系统 v1.0

- 测试日期：2026-12-09（Asia/Shanghai）
- 测试类型：后端接口、前端 UI（桌面 + 移动端视口）、账单导入、统计/预算、租户隔离、部署与备份恢复
- 结论：**有条件通过（CONDITIONAL PASS）**。核心主流程与全部验收项对应的功能路径均通过；发现 3 个缺陷（2 个 P2、1 个 P3），均不造成财务数据错账，但建议在正式发布前修复 P2。

---

## 1. 结果总览

| 测试套件 | 结果 | 说明 |
| :--- | :--- | :--- |
| 后端 pytest（`backend/tests`） | **37 / 37 通过** | 含 t001/t002/t003，10.84s |
| 前端 vitest（`frontend/src/__tests__`） | **10 / 10 通过** | 5 个测试文件 |
| 前端 `vue-tsc --noEmit` | **通过** | 无类型错误 |
| 前端 `vite build` | **通过** | 1,339.65 kB 主包（gzip 449.80 kB），有体积告警 |
| API 端到端（真实 HTTP + PostgreSQL） | **443 / 443 通过** | 8 个章节，覆盖鉴权/账户/分类/流水/统计/预算/导入/租户 |
| UI 端到端（Playwright + Chrome，桌面 + 移动视口） | **158 / 159 通过** | 唯一失败为已确认缺陷 D-01 |
| 数据一致性审计（最终状态） | **66 / 66 通过** | 余额恒等式、三数相等、预算同源、批次/流水形状 |
| Docker Compose 部署（nginx + FastAPI + PG16） | **10 / 10 通过** | 生产构建经 nginx 实测登录/记账/大小限制/CORS |
| 备份 + 隔离恢复 + `cleanup-expired` | **通过** | 压缩 dump、`pg_restore` 到临时库、核心表可读、临时库销毁 |
| Docker 镜像构建（backend/frontend） | **通过** | 两镜像均成功构建 |
| Android APK/模拟器 | **未执行** | 无 Android SDK/模拟器；完成静态配置核对 |

> 统计口径：API 的 443 条为脚本内逐条断言；UI 的 159 条为页面/按钮级断言；一致性审计 66 条为独立复核。

---

## 2. 测试环境与数据

### 2.1 环境

- OS：Windows（PowerShell 7）
- Node.js 24.22.0 / npm 11.19.1；Python 3.12.15
- PostgreSQL 16.16（Docker 容器 `bookkeeping-pg16-t003`，QA 库 `bookkeeping_qa`，端口 15432）
- 后端：FastAPI + Uvicorn，`127.0.0.1:18001`
- 前端：Vite Dev Server，`127.0.0.1:8720`（代理到 18001）
- 浏览器：Chrome headless（playwright-core 1.65.2）
- 部署验证：Docker Compose 项目 `bkqa`，nginx 入口 `127.0.0.1:18081`
- 自动化账号：`qa_admin`（QA 专用，非生产账号）

### 2.2 接近真实的数据

- 账户 7 个：招商银行储蓄卡、支付宝余额、微信零钱、现金钱包、招商银行信用卡（负余额）、交通银行储蓄卡、临时测试账户。
- 默认两级分类 12 个一级 / 全部二级；另建/归档/删除测试分类。
- 手工流水覆盖 2026-08 ~ 2026-12：工资、奖金、利息、房租、餐饮、咖啡、外卖、打车、购物、医疗、电影、旅游、聚餐、书籍、转账、部分退款、跨月退款。
- 微信账单：`.xlsx`（原生日期、列序变化、11 行含 1 行交易关闭）+ 旧版 `.csv`（同事件 ID 乱序、跨文件去重）。
- 支付宝账单：GB18030 与 UTF-8-SIG 两种编码、`¥`/千分位/尾部 `\t`/尾部注释。
- 预算：总预算、8 个一级分类预算、已停用分类预算、负数净支出、清空/沿用/边界 80%/100%。
- 资源限制夹具：>10 MB、>10,000 行、>300,000 单元格、缺列、三位小数、非法扩展名。

---

## 3. 功能覆盖

### 3.1 鉴权与基础

- 健康检查、时区、CORS 预检。
- 登录成功/错误密码/不存在用户；未带 Token、畸形 Token、伪造签名、过期 Token（`TOKEN_EXPIRED`）。
- `/auth/me`；登录返回 30 天有效期。
- 401 自动清理 Token 并跳转登录页（UI 实测）。

### 3.2 账户

- 新增（含负期初、各账户类型）、编辑名称/类型、余额不受编辑影响。
- 重名 409、空名/非法类型 422、编辑不存在 404。
- 停用/重新启用、`include_archived` 过滤、总资产/启用资产口径。
- 引用停用账户记账 409；删除无流水账户 204；删除有流水账户 409；删除后 404。

### 3.3 两级分类

- 默认 9 个支出一级 / 3 个收入一级，均含二级。
- 新增一级/二级、同级重名 409、父子方向不一致 400、三级分类 422。
- 重命名、停用、重新启用、删除空分类、删除有子分类 409、删除有流水 409。
- 引用停用分类记账 409；按 `flow_type`/`include_archived` 过滤。
- 已停用一级分类在统计与预算页仍可展示并标记。

### 3.4 流水（4 种类型）

- 支出/收入/退款/转账创建、编辑金额、编辑账户、改类型、改转账、退款关联原支出、删除。
- 非法金额（0/负数/浮点）、转账同账户、支出带转入账户、转账带分类、引用一级分类、非法时间、非法类型、分类方向不匹配、退款指向收入/不存在流水等全部按契约报错。
- 幂等键：同 key + 同 payload 连发 5 次仅 1 条/1 次扣款；同 key 不同 payload 409；删除后重放旧 key 不重建；超长 key 422。
- 10 路并发同幂等键仅写 1 条；并发 PUT/DELETE 无 5xx，最终余额无漂移。
- 列表：月份、类型、一级分类、账户（含转入）、关键字、批次、分页、scope 统计、非法月份 422。
- 批量改分类：混合收支 400、正常更新 2 条并立即可查。
- 每次变更后均校验 `initial + INCOME - EXPENSE + TRANSFER_IN - TRANSFER_OUT + REFUND == current`。

### 3.5 统计与复盘

- 2026-09 ~ 2026-12 逐月：`monthly.net_expense == Σcategories.net_expense == transactions.scope_net_expense` 三数严格相等。
- 收入、退款、结余公式；归档分类仍参与分类加总。
- UTC+8 边界：10-31 23:59:59、11-30 23:59:59、12-01 00:00:00 严格归月；11 月流水不串入 12 月。
- 跨月退款：10 月购物 899.00 的退款发生在 12 月，10 月退款为 0，12 月购物退款含该 899.00。
- 近 6/12 个月趋势点数、起止月份、与月度统计一致；非法月数/月份 422。
- UI 环形图下钻、下钻内改分类、KPI 与后端一致、空月份无 `NaN`/`Infinity`。

### 3.6 预算

- 未设置 UNSET；总额 7,000 元时净支出 6,418.60 元 → WARNING 91.69%；总预算等于净支出 → OVER 且超支 0；低于 80% NORMAL、恰好 80% WARNING。
- 分类预算：购物 111.98% OVER 超支 59.90；娱乐净支出 -120 元 → 使用率 0、剩余 620；医疗 93.2% WARNING；教育 79.8% 仍 NORMAL。
- 已停用分类：有预算/有消耗时展示 `(已停用)`；修改 409；允许清除旧预算；清除后仍有消耗继续展示。
- 清除总预算（null）→ UNSET；重新设置；分类预算修改/清除/重设。
- 沿用上月：复制启用分类、跳过已停用分类、总额一致；上月无预算 404。
- 二级分类/不存在分类/金额 0/非法月份的错误路径。
- UI 预算页与后端逐项一致、空月份无异常。

### 3.7 微信 / 支付宝账单导入

- 微信 `.xlsx`：动态定位表头、Excel 原生日期、列序变化、无效状态过滤（1 行交易关闭）。
- 微信旧版 `.csv`：同事件 ID 乱序、跨文件部分去重（4 重复 + 2 新增）。
- 支付宝 GB18030 / UTF-8-SIG：编码自适应、`¥`/千分位/尾部制表符清洗、尾部注释截断。
- 归类：关键词规则（美团/星巴克/滴滴/京东）、平台映射（肯德基/国家电网）、退款回溯（REFUND_TRACE）、无说明个人二维码置顶 UNCONFIRMED。
- 支付方式单边记忆、转账双边记忆自动回填。
- 提交校验：缺行、跨用户账户、不存在账户、归档账户/分类、分类方向不匹配、重复暂存行、转账同账户 → 422 且零写入。
- 幂等与去重：重复上传全部标记重复、入库 0/跳过 N；提交已入库/已撤销/过期预览/不存在批次。
- 整批撤销：删除全部、余额精确回退；重复撤销 409；批次内改金额/删流水后 409 BATCH_MUTATED 并列出冲突 ID；恢复原值后可撤销。
- 资源限制：>10 MB 413、>10,000 行 422、>300,000 单元格 422、缺列 400、三位小数 400、`.xls`/`.xlsx` 平台不匹配 422。
- 批次历史只含 COMMITTED/ROLLED_BACK；放弃预览后提交 404。

### 3.8 多租户隔离

- 第二用户账户/流水/统计/批次均为空。
- 跨用户编辑/删除流水 404、引用账户记账 404、设置预算 404、编辑账户/分类 404。

### 3.9 桌面 UI 按键清单（全部实测）

- 登录：登录、显示/隐藏服务器地址、非法 URL 拦截、错误密码、空表单。
- 侧边栏：6 个导航、`+ 记一笔`、`退出`。
- 月度复盘：`‹`/`›`、6/12 个月切换、分类列表下钻、下钻内改分类、`收起`。
- 流水：`‹`/`›`、类型/账户/关键字筛选、`筛选`、`重置`、`重置筛选`、勾选、批量`应用修改`、`编辑`、`删除`→`取消`/`确认删除`。
- 记一笔：4 个类型页签、金额输入清洗、分类一级/二级选择、账户/转入账户、日期时间、商户/备注、`保存`、空金额/同账户校验。
- 账户：`显示已停用`、`+ 新增账户`、`编辑`、`停用`/`重新启用`、`删除`、弹窗`取消`/`保存`、重名、负期初。
- 分类：支出/收入页签、`显示已停用`、新增一级、`+ 子分类`、`添加`、`重命名`/`保存`/`取消`、`停用`/`启用`、`删除`。
- 预算：`‹`/`›`、`编辑总预算`/`保存`/`取消`、`清除`、`立即设置`、分类`修改`/`清除预算`/`设置预算`、`沿用上月预算`。
- 导入：微信/支付宝来源、文件选择、`解析预览`、支付方式映射、记住支付方式、记住商户分类、双边转账映射、`确认入库`、`放弃本次预览`、`新建导入`/`导入批次历史`、`整批撤销`→`取消`/`确认撤销`。
- 移动端：底部`流水`/`+ 记一笔`/`资产与设置`、`← 返回`、保存、`退出登录`；竖屏无横向溢出；记账页隐藏底部导航。

### 3.10 部署与运维

- 后端/前端 Docker 镜像均构建成功。
- Compose 三容器（PG16 + backend + nginx）健康启动，经 nginx 访问 `/api/v1/health`、SPA fallback、登录、新增账户、记账、余额扣减、CORS 全部通过。
- nginx 12 MB 限制：11 MB 文件到达 API 返回 `413 FILE_TOO_LARGE`；13 MB 被 nginx 直接拦截。
- 备份：容器内 `pg_dump -Fc | gzip -9` 生成 9,932 字节非空文件，`gzip -t` 通过。
- 恢复：`pg_restore` 到隔离库 `bk_restore_verify` 成功，核心表可读（1 用户 / 1 账户 / 1 流水），临时库销毁成功。
- `python -m app.cli cleanup-expired` 正常执行并输出计数。

### 3.11 Android 静态核对（未构建 APK）

- `AndroidManifest.xml` 引用 `network_security_config`，Release `cleartextTrafficPermitted="false"`。
- `capacitor.config.ts`：`androidScheme: https`、Keyboard resize、StatusBar 配置。
- `src/native/capacitor.ts`：Preferences 持久化 Token、401 统一跳转、返回键二级页 `router.back()`、一级页 2 秒内再按退出。
- `style.css`：`safe-top`/`safe-bottom` 使用 `env(safe-area-inset-*)`。
- CORS 白名单含 `https://localhost`、`capacitor://localhost`。
- 未执行：Debug/Release APK 构建、真机安装、软键盘/刘海屏/物理返回键实机验证。

---

## 4. 缺陷

### D-01（P2，已确认）401/网络错误时首页初始化产生未捕获 Promise 异常

**表现**

使用过期/非法 Token 直接打开以下页面，页面能正确跳回登录页并显示提示，但浏览器控制台出现未捕获异常：

```
ApiError: 登录令牌无效
    at apiRequest (.../src/api/client.ts:93)
    at async Proxy.fetchAccounts (.../src/stores/accounts.ts:12)
    at async Promise.all (index 0)
    at async .../src/pages/TransactionsPage.vue:121
```

受影响页面（均复现）：

| 页面 | 代码位置 | 未捕获调用 |
| :--- | :--- | :--- |
| 流水明细 | `frontend/src/pages/TransactionsPage.vue:132-135` | `Promise.all([accountsStore.fetchAccounts, categoriesStore.fetchCategories])` |
| 账单导入 | `frontend/src/pages/ImportsPage.vue:312-318` | `Promise.all([fetchAccounts, fetchCategories, fetchBatches])` |
| 月度复盘 | `frontend/src/pages/DashboardPage.vue:178-182` | `await categoriesStore.fetchCategories(false)` |

**原因**

`onMounted(async () => { ... })` 内直接 `await` 会抛 `ApiError` 的 store 请求，没有 `try/catch`；`apiRequest` 在 401 时先调用统一 `unauthorizedHandler` 跳转，再把同一个 `ApiError` 抛出，导致 mounted 钩子的 Promise 成为未处理拒绝。网络错误（`NETWORK_ERROR`/`NETWORK_TIMEOUT`）时同样会触发。

**影响**

- 不影响最终跳转和登录态清理，无数据损坏。
- 控制台出现未处理异常；生产环境可能触发全局错误上报/错误覆盖层；开发者工具中表现为 “Unhandled error during execution of mounted hook”。

**建议**

在这三处 `onMounted` 内包 `try/catch`，或在 store 的 `fetch*` 中吞掉已由 `unauthorizedHandler` 处理的 401；同时补一条网络错误时的回归用例。

**证据**

- `evidence/logs/repro_401_loop.log`（5/5 复现，含堆栈）
- `evidence/logs/repro_401_routes.log`（按路由复现）
- `evidence/logs/ui_e2e.json` 中唯一失败项

---

### D-02（P2，已确认）导入预览会把“父分类已停用、子分类仍启用”的二级分类当作自动归类结果

**复现步骤**

1. 停用一级分类「医疗健康」（id=24），其子分类「医疗」（id=25）仍为启用。
2. 上传微信 CSV，`交易类型=医疗健康`，商户「益丰大药房」。
3. 预览返回 `suggested_category_id=25`、`match_source=PLATFORM_MAP`。
4. 直接按建议提交 → `422 IMPORT_VALIDATION_FAILED`，detail：`{"field":"category_id","code":"ARCHIVED","message":"不能引用已停用分类"}`。

**原因**

- `backend/app/services/categorizer.py:33-43` 的 `_load_categories` 加载了全部二级分类，不区分父分类是否停用。
- 关键词/商户/平台映射分支只检查 `category.is_archived`（`:113-118`、`:126-131`、`:54-57`），没有检查父一级分类是否停用。
- 提交阶段 `import_service._load_category`（`:235-247`）会正确检查父分类并拒绝，故表现为“预览看起来已归类，提交才失败”。

**影响**

- 用户看到“平台映射/规则命中”的绿色归类，实际提交被 422 拒绝；需手动改分类。
- 不写脏数据、不破坏余额，但违反“四级归类可复现准确率/待确认置顶”的产品预期，且 UI 下拉中该分类已被过滤，用户会看到空白选项。

**建议**

- 在 `_load_categories`/`_find_platform_category` 中同时校验 `parent.is_archived`；
- 父分类停用的二级分类不参与自动归类，统一落到 `UNCONFIRMED`（待确认）。

**证据**

- `evidence/logs/archived_parent_bug.json` / `.log`

---

### D-03（P3，代码审查确认，未构造 201 条数据实测）编辑页按“全局最新 200 条”查找流水

**位置**：`frontend/src/pages/RecordPage.vue:190-195`

```ts
const list = await apiRequest<TransactionListResponse>("/transactions?page=1&page_size=200");
const target = list.items.find((t) => t.id === editId.value);
if (!target) { errorMessage.value = "未找到该笔流水"; return; }
```

**影响**

当账本累计流水超过 200 条后，编辑较早的流水（不在全局最新 200 条内）会提示“未找到该笔流水”，无法编辑/删除。对长期使用是实际可用性风险。

**建议**

- 增加 `GET /transactions/{id}` 单条接口（推荐）；
- 或按 `month`/`created_at` 缩小查询范围并分页查找。

---

## 5. 观察与风险（非阻塞）

| ID | 观察 | 说明/建议 |
| :--- | :--- | :--- |
| O-01 | 导入并发上限 429 仅由 pytest（monkeypatch 慢解析）验证 | 单 Uvicorn worker 下预览解析是同步执行，HTTP 层难以真实触发 >2 并发；`_ACTIVE_PREVIEWS` 为进程内字典，多 worker/多副本不共享。若部署多副本，需 Redis 等共享计数。 |
| O-02 | 15s 解析超时 408 仅由 pytest（monkeypatch `PARSE_TIMEOUT_SECONDS=-1`）验证 | 实际 HTTP 未构造 15s 解析文件；逻辑路径已覆盖。 |
| O-03 | 前端无 `.dockerignore`，构建上下文 227.2 MB | 构建成功，但 `COPY . .` 会把 Windows `node_modules`、`dist`、`android` 带入 builder 层，构建慢且易产生平台差异；建议补 `.dockerignore`。 |
| O-04 | 部分错误码没有中文兜底文案 | `backend/app/errors.py` 缺少 `IMPORT_VALIDATION_FAILED`、`BATCH_MUTATED`、`BATCH_ALREADY_COMMITTED`、`PREVIEW_EXPIRED` 等；`BATCH_MUTATED` 的 `message` 会退化为 code。前端已做专门提示，API 直连时提示不友好。 |
| O-05 | 流水页批量分类下拉包含收入分类 | 对支出流水选收入分类会返回 400 `CATEGORY_FLOW_MISMATCH`，UI 有错误提示；建议按当前选中流水的方向过滤选项。 |
| O-06 | 记录页手工退款不写 `refund_of_transaction_id` | 手工退款可正常记账/冲减，但不关联原支出；导入退款会关联。若产品要求手工补录也回溯原单，需补选择器。 |
| O-07 | 账户编辑不提供期初余额修改 | 与 PRD “显式维护期初余额”存在解释空间；当前仅新增时可填，编辑仅名称/类型。 |
| O-08 | 移动端底部导航只有 3 项 | 与 PRD“移动端聚焦记账/流水/资产”一致；预算/导入/分类通过桌面端使用。 |

---

## 6. 验收标准对照

| 验收项 | 结果 | 证据/说明 |
| :--- | :--- | :--- |
| AC-IMP-01 微信 xlsx/csv 双格式、列契约、动态表头 | 通过 | API E2E 7.1；pytest |
| AC-IMP-02 支付宝 GB18030/UTF-8-SIG 与清洗 | 通过 | API E2E 7.2；金额/单号/¥/制表符 |
| AC-IMP-03 无效状态零入库、转账/退款识别 | 通过 | 交易关闭 1 行被剔除；10 条有效不含该行；退款 parent 持久化 |
| AC-IMP-04 单边/双边映射记忆与余额联动 | 通过 | 二次预览自动回填；余额变化精确到分 |
| AC-IMP-05 跨文件幂等、部分退款、碰撞 | 通过 | 全重复 0 新增；乱序 4 重复 + 2 新增；pytest 碰撞夹具 |
| AC-IMP-06 四级归类与 85% 准确率 | 通过 | pytest labeled benchmark 断言 `correct/denominator >= 0.85`；商户记忆回填实测 |
| AC-IMP-07 整批撤销与防篡改 | 通过 | 撤销余额回退；改金额/删流水均 409 并列出冲突 ID |
| AC-IMP-08 服务端校验与资源限制 | 通过（429/408 为 pytest 路径） | 422 零写入、413/422 行/单元格、400 缺列/精度、410 过期、409 重复提交 |
| AC-LED-01 组合操作/并发余额零误差 | 通过 | API E2E 编辑链 + 并发 PUT/DELETE + 最终 66 项恒等式 |
| AC-LED-02 幂等键 | 通过 | 5 连发/不同 payload/删除后重放/10 路并发 |
| AC-LED-03 删除保护与归档 | 通过 | 账户/分类 409、空对象 204、归档引用 409 |
| AC-SYNC-01 手机↔网页实时一致 | 通过 | 移动端记账后桌面刷新立即可见；统计/账户同源 |
| AC-SYNC-02 鉴权生命周期与租户隔离 | 通过 | 401 三种、跨用户 404、数据库复合外键由 pytest 覆盖 |
| AC-SYNC-03 备份与恢复冒烟 | 通过（核心命令实测） | dump/gzip/pg_restore/临时库/清理；脚本未在 Bash 下原样执行 |
| AC-STAT-01 三数严格相等 | 通过 | 各月 + 归档分类 + 最终审计 66/66 |
| AC-STAT-02 UTC+8 跨月边界 | 通过 | 10/11/12 月边界事务逐条验证 |
| AC-STAT-03 环形图下钻与批量改分类 | 通过 | 分类列表下钻 + 下钻内改分类 + 批量改分类 |
| AC-STAT-04 预算预警/归档/沿用/极端容错 | 通过 | 80%/100%/负数/清空/沿用/空月/无 NaN |
| AC-AND-01 APK 构建/安全策略/登录持久化 | 未执行 APK；静态通过 | 无 Android SDK/模拟器；配置核对完成 |
| AC-AND-02 竖屏/安全区/返回键 | 未执行真机；静态通过 | CSS 安全区、返回键逻辑、移动视口无溢出 |
| AC-AND-03 弱网/断网表单保护 | 未执行真机 | 前端网络错误会抛 `NETWORK_ERROR` 并保留表单；未用飞行模式实测 |

---

## 7. 未执行项与限制

1. **Android APK**：未安装 Android SDK/模拟器，未执行 `./gradlew assembleDebug/assembleRelease`、真机登录/杀后台/软键盘/刘海屏/物理返回键/飞行模式。
2. **饼图扇区点击**：ECharts canvas 扇区坐标点击未单独构造；使用同一点击处理函数的“分类列表下钻”完成下钻验证。
3. **Bash 脚本原样执行**：宿主无可用 Bash/WSL；`backup.sh`/`verify-restore.sh` 的核心命令在容器内等价执行并验证。
4. **真实弱网/断网**：未用 Chrome DevTools offline/网络限速复测；只验证了网络错误提示与表单保留的代码路径。
5. **多副本并发 429**：单 worker 环境无法真实触发 >2 并发解析；该限制由 pytest monkeypatch 验证。

---

## 8. 证据索引

均在 `.collab/tasks/QA-v1/evidence/`：

- `logs/api_e2e.json` / `api_e2e.log`：443 条 API 断言明细
- `logs/ui_e2e.json` / `ui_e2e.log`：159 条 UI 断言明细（1 条已知缺陷）
- `logs/integrity.json` / `integrity.log`：最终一致性审计 66 条
- `logs/compose_e2e.json` / `compose_e2e.log`：Compose/nginx 10 条
- `logs/compose_ui.log`：生产构建经 nginx 的 Playwright 登录验证
- `logs/docker_backend_build.log` / `docker_frontend_build.log`：镜像构建
- `logs/compose_up.log`：Compose 启动
- `logs/repro_401_loop.log`、`repro_401_routes.log`：D-01 堆栈
- `logs/archived_parent_bug.json` / `.log`：D-02 复现
- `screenshots/01-login.png` ~ `10-mobile-transactions.png`
- `scripts/`：可复跑脚本（`api_e2e.py`、`ui_e2e.cjs`、`gen_bills.py`、`final_integrity.py`、`compose_e2e.py`、`reset_qa.ps1`、`restore_qa.ps1`、复现脚本）

---

## 9. 发布建议

1. **必须修复（建议）**：D-01（未捕获 401/网络异常）和 D-02（已停用父分类被自动归类）后再发布生产。
2. **建议修复**：D-03（编辑 >200 条流水）+ O-05（批量分类按方向过滤）。
3. **发布前补测**：Android Debug/Release APK 与真机弱网/返回键/安全区；多副本部署下的导入 429 共享限流。
4. 当前状态：**核心记账、导入、统计、预算、租户隔离、容器部署与备份恢复均可正常使用，无错账/数据丢失迹象**；上述 3 个缺陷均为可用性/提示层面，不阻塞数据正确性。
