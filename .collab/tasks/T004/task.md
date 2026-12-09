# T004 — 前端基础架构、登录与移动端快捷记账 / 流水 / 资产页面

## 1. 权威设计基线
* 仅以 `.collab/design/current/`（当前已锁版 `v4 / APPROVED`）为准：
  * `DESIGN_SYSTEM.md`（全部色彩 Tokens、等宽数字 `tabular-nums`、金额格式化、按钮防重态、Loading/Empty/Error 全局状态）
  * `PAGE_STRUCTURE.md`（`< 768px` 移动端底部导航壳层、`>= 768px` 桌面侧边栏壳层、路由表、默认重定向与 401 统一跳转）
  * `UI_SPEC.md` §1（登录页）、§2（快捷记账与编辑页）、§3（流水列表页）、§7（账户管理页）
  * `API_SPEC.md` §1–§5、§7（`/stats/monthly` 供顶部收支条消费；注意后端已确认响应结构：`stats/trend` 为 `{ months }`，`budgets` 为 `{ month, total, categories }`，`PUT /budgets` 返回单个 `BudgetItem`）
  * `ACCEPTANCE_CRITERIA.md`：`AC-LED-02`（前端防重 + 幂等键）、`AC-SYNC-01`、`AC-AND-02`（竖屏安全区与软键盘滚动布局）、`AC-AND-03`（断网/弱网保留表单并复用幂等键）

## 2. 允许修改/新建的文件范围
* 仅限 `frontend/` 目录下文件：
  * 项目脚手架：`frontend/package.json`、`tsconfig.json`、`vite.config.ts`、`index.html`、`tailwind.config.*` / CSS Tokens
  * `frontend/src/utils/`：
    * `money.ts`（纯整数分 $\leftrightarrow$ 元字符串转换与严格两位小数校验，**严禁 `float` 运算**）
    * `time.ts`（东八区 `UTC+8` 当前时间、`YYYY-MM` 月份切换、`ISO-8601 +08:00` 格式化）
    * `idempotency.ts`（UUID 幂等键生成与表单变更重置）
    * `storage.ts`（统一凭证与 `serverUrl` 存储抽象：Web 用 `localStorage`，预留 Capacitor Preferences 桥接点供 `T006` 无缝接入）
  * `frontend/src/api/client.ts`（动态 `serverUrl` + `Authorization: Bearer` 注入 + 401 `TOKEN_EXPIRED`/`INVALID_TOKEN` 原子清态并跳转 `/login` + 统一错误码解析）
  * `frontend/src/stores/`：`auth.ts`（登录/登出/切换 `serverUrl` 原子清 Token 与全部业务 store）、`accounts.ts`、`categories.ts`
  * `frontend/src/layouts/`：`MobileLayout.vue`（顶部安全区 + 3 入口底部导航：流水 / 记一笔 / 资产与设置）、`DesktopLayout.vue`（侧边栏壳层，为 T005 页面预留清晰占位路由）
  * `frontend/src/pages/`：
    * `LoginPage.vue`（`/login`，含可折叠服务器地址配置与 HTTPS/本地调试校验）
    * `RecordPage.vue`（`/record` 与 `/transactions/:id/edit`，支持支出/收入/转账/退款、金额大输入、二级分类选择器 `CategoryPicker.vue`、单/双边账户选择、日期时间与备注、Loading 禁用态 + 幂等键重试、失败保留表单不清空、编辑态删除二次确认）
    * `TransactionsPage.vue`（`/transactions`，移动端按日分组流水 + 月份切换与来自 `GET /api/v1/stats/monthly` 的收支条；桌面端筛选表格与批量改分类入口）
    * `AccountsPage.vue`（`/accounts`，展示总资产 `total_balance_cents` 与启用资产 `active_balance_cents`、新增/编辑/停用/删除账户并正确处理 `409 ACCOUNT_IN_USE`，移动端附退出登录与服务器地址显示）
  * `frontend/src/router/index.ts`（路由守卫、移动端默认 `/transactions`、桌面端默认 `/dashboard`）
  * `frontend/src/__tests__/`（Vitest 单元测试）

## 3. 本期明确不做（Out of Scope）
* 不实现电脑端月度复盘 ECharts 图表下钻（`/dashboard`）、账单导入预览与批次撤销（`/imports`）、预算管理（`/budgets`）、分类管理（`/categories`）——这些留给 `T005`（本轮仅放轻量占位页保证侧边栏路由不报 404）。
* 不初始化 `frontend/android/` Capacitor 原生工程（留给 `T006`）。
* 不动 `backend/`、`deploy/`、`.collab/design/`、`.collab/decisions/`、`.collab/state.json`。

## 4. 验收与自检命令
1. `npm run typecheck`（或 `vue-tsc --noEmit`）与 `npm run build` 零错误通过。
2. `npm run test`（Vitest）全部通过，必须覆盖：
   * `money.ts`：元字符串转整数分（`0.01`, `12.34`, `1999.99`, 非法 3 位小数/负数拒绝）与分转元格式化（含负净支出），全程无浮点误差；
   * `auth` / `api/client`：切换 `serverUrl` 原子清空旧 Token 与状态；收到 `401 TOKEN_EXPIRED` 自动清理并跳转 `/login`；
   * `RecordPage` 表单逻辑：提交失败不清空表单且复用同一 `Idempotency-Key`，修改表单内容后生成新 `Idempotency-Key`。
3. 完成后按 `AGENTS.md` 将执行报告写入 `.collab/tasks/T004/summary-manual-01.md`，最后一行输出 `STATUS: READY_FOR_ACCEPTANCE` 或 `STATUS: BLOCKED_BY_DESIGN`。
