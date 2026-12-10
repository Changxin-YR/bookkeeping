# QA-v1 证据索引

| 文件 | 内容 |
| :--- | :--- |
| `logs/api_e2e.json` | API E2E 443 条断言（含逐条 name/ok/detail） |
| `logs/api_e2e.log` | API E2E 运行日志（PASS/FAIL） |
| `logs/ui_e2e.json` | UI E2E 159 条断言 + 控制台错误 |
| `logs/ui_e2e.log` | UI E2E 运行日志 |
| `logs/integrity.json` / `integrity.log` | 最终余额/三数相等/预算同源/批次形状审计 66 条 |
| `logs/compose_e2e.json` / `compose_e2e.log` | Compose + nginx + 文件大小 + CORS 10 条 |
| `logs/compose_ui.log` | 生产构建经 nginx 的 Playwright 登录验证输出 |
| `logs/docker_backend_build.log` | 后端 Docker 镜像构建日志 |
| `logs/docker_frontend_build.log` | 前端 Docker 镜像构建日志 |
| `logs/compose_up.log` | Compose 三容器启动日志 |
| `logs/repro_401_loop.log` | D-01：5 次循环复现未捕获 401 异常（含堆栈） |
| `logs/repro_401_routes.log` | D-01：按路由复现（Dashboard/Transactions/Imports） |
| `logs/repro_401.log` | D-01 首次复现（偶发） |
| `logs/archived_parent_bug.json` / `.log` | D-02：停用父分类仍被 PLATFORM_MAP 归类、提交 422 |
| `screenshots/01-login.png` | 登录页 |
| `screenshots/02-dashboard.png` | 月度复盘 |
| `screenshots/03-transactions.png` | 流水明细 |
| `screenshots/04-record-list.png` | 记一笔后列表 |
| `screenshots/05-accounts.png` | 账户管理 |
| `screenshots/06-categories.png` | 分类管理 |
| `screenshots/07-budgets.png` | 预算管理 |
| `screenshots/08-imports.png` | 导入批次历史（含 BATCH_MUTATED） |
| `screenshots/09-mobile-accounts.png` | 移动端资产与设置 |
| `screenshots/10-mobile-transactions.png` | 移动端流水 |
| `scripts/api_e2e.py` | API E2E 主脚本（需 QA API 在 18001、QA 库） |
| `scripts/ui_e2e.cjs` | Playwright UI E2E 主脚本（需 Vite 8720） |
| `scripts/gen_bills.py` | 微信/支付宝/资源限制测试账单生成器 |
| `scripts/final_integrity.py` | 最终一致性审计 |
| `scripts/compose_e2e.py` | Compose/nginx 部署测试 |
| `scripts/compose_ui.cjs` | 生产构建 Playwright 验证 |
| `scripts/reset_qa.ps1` | 重建 QA 库 + 迁移 + 种子 + 启动 API |
| `scripts/restore_qa.ps1` | 从 `api_state.dump` 恢复快照并重启 API |
| `scripts/api_state.dump` | QA 库快照（仅测试数据；用于复跑） |
| `scripts/repro_401*.cjs` | D-01 复现脚本 |
| `scripts/repro_archived_parent.py` | D-02 复现脚本 |

> 说明：测试使用 QA 专用库 `bookkeeping_qa` 和 QA 账号；未使用生产数据/生产密钥。`api_state.dump` 为 QA 数据快照（含 QA 账号的密码哈希，无明文密码），仅用于本地复跑。
