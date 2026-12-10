# QA-v1 r2 复核证据索引

| 文件 | 内容 |
| :--- | :--- |
| `logs/pytest_r2.log` | 后端 pytest 37/37 |
| `logs/vitest_r2.log` | 前端 vitest 10/10 |
| `logs/typecheck_r2.log` / `build_r2.log` | 前端类型检查与生产构建 |
| `logs/api_e2e.json` / `api_e2e_r2.log` | API E2E 443/443 |
| `logs/ui_e2e.json` / `ui_e2e_r2.log` | UI E2E 159/159 |
| `logs/integrity.json` / `integrity_r2_final.log` | 最终一致性审计 67/67 |
| `logs/repro_401_r2.log` | D-01：5 次循环无 pageerror |
| `logs/repro_401_routes_r2.log` | D-01：Dashboard/Transactions/Imports 三路由无 pageerror |
| `logs/d02_fixed.json` / `d02_fixed.log` | D-02：归档父分类行 UNCONFIRMED；手动有效分类可入库；关键词归类回归 |
| `logs/d03_setup.json` / `d03_setup.log` | D-03：201 条压测数据、基线不在最新 200 条、GET 单条结果 |
| `logs/d03_ui.json` / `d03_ui.log` | D-03：历史流水编辑页金额/商户正确，未出现“未找到该笔流水” |
| `logs/get_single_types.log` / `.json` | 四种流水类型的 GET 单条接口均 200 |
| `logs/archived_parent_edit.log` | D-04 遗留问题：归档父分类编辑显示空白，保存不丢分类 |
| `logs/compose_e2e.json` / `compose_e2e_r2.log` | Compose + nginx 10/10 |
| `logs/compose_up_r2.log` / `compose_ui_r2.log` | 修复后重新构建/启动及生产构建登录验证 |
| `scripts/` | r2 定向复核脚本（D-02/D-03/401/归档编辑） |

> r1 全量证据仍保留在 `../evidence/`；r2 只覆盖修复复核和回归。
