# T005 & T006 REPORT — 电脑网页端复盘/导入/预算/分类 + Capacitor 安卓工程 + Docker 部署与备份恢复

- **状态**: `PASS`（按用户指令由 Antigravity 直接构建并验证通过）
- **设计版本**: `v4 / APPROVED`
- **T005 核心产出**:
  - `frontend/src/pages/DashboardPage.vue`（ECharts 近 6/12 月收支趋势图 + 一级分类环形图点击下钻 + 行内改分类即时刷新 + 负净支出容错）
  - `frontend/src/pages/ImportsPage.vue`（微信 `.xlsx`/`.csv` 与支付宝 `.csv` 上传预览、摘要卡、支付方式映射记忆、待确认/碰撞/未映射转账强制置顶、双边转账映射、放弃预览、幂等提交与逐行 `422` 错误高亮、历史批次整批撤销与 `409 BATCH_MUTATED` 冲突展示）
  - `frontend/src/pages/BudgetsPage.vue`（总预算 + 一级分类预算、`<80%`/`80%~99.9%`/`>=100%` 预警着色、负净支出 0% 进度条、`沿用上月预算`、归档分类 `(已停用)` 只读但保留 `清除预算`）
  - `frontend/src/pages/CategoriesPage.vue`（支出/收入两级分类树增删改与停用/启用）
  - `frontend/src/__tests__/{budgets_page,imports_page}.test.ts`（`5 files, 10 passed`）
- **T006 核心产出**:
  - `frontend/capacitor.config.ts`、`frontend/src/native/capacitor.ts`（Preferences 凭证持久化、StatusBar 安全区、系统返回键二级返回/首页双击退出）、`frontend/android/` 工程（Debug/Release 分离 `network_security_config.xml`、`npx cap sync android` 通过）
  - `backend/Dockerfile`、`frontend/Dockerfile`、`deploy/{docker-compose.yml,nginx.conf,.env.example,backup.sh,verify-restore.sh}`、`README.md`
