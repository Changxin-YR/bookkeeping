# summary-manual-02 — 修复提交最终复核

- 时间：2026-12-09 14:26 ~ 14:35（Asia/Shanghai）
- 复核提交：`652b9c2`（D-01/D-02/D-03 修复）+ `0a4067a`（trend 参数 / Vite proxy）
- 状态：**PASS（通过）**
- 源码改动：无；仅新增复核脚本、日志与报告。

## 结果

| 套件 | 结果 |
| :--- | :--- |
| 后端 pytest | 37/37 |
| 前端 vitest | 10/10 |
| 前端 typecheck / build | 通过 |
| API E2E | 443/443 |
| UI E2E | **159/159（原 1 个 D-01 失败项已转通过）** |
| 最终一致性审计 | 67/67 |
| Docker Compose + nginx | 10/10 |
| 备份 / 隔离恢复 / cleanup | 通过 |
| 生产构建经 nginx Playwright 登录 | 通过，0 console error |
| D-01 定向复核 | 5/5 循环 + 3/3 路由无 `pageerror` |
| D-02 定向复核 | 8/8（归档父分类行改 UNCONFIRMED；正常关键词归类不受影响） |
| D-03 定向复核 | GET 单条 200；缺失/跨用户 404；252 条数据下编辑不在最新 200 条内的流水成功 |

## 缺陷关闭

- **D-01 关闭**：三个页面 `onMounted` 已捕获 401/网络异常，无未处理 Promise。
- **D-02 关闭**：`_load_categories` 只加载“自身与父级均启用”的二级分类，归档父分类不再被自动归类。
- **D-03 关闭**：新增 `GET /transactions/{id}`，编辑页改用单条接口；历史流水可正常编辑。

## 遗留（P3，不阻塞发布）

- **D-04**：编辑“父分类已停用、子分类启用”的流水时，`category_is_archived` 仅反映子分类，分类选择器显示空白且无“保留历史分类”提示；保存时原分类保留、无数据损坏。
- 位置：`backend/app/services/ledger.py:318`；`frontend/src/pages/RecordPage.vue:210`。
- 建议：序列化时用 `category.is_archived or category_l1.is_archived` 计算该字段。

## 证据

- 详细复核报告：`REPORT-r2.md`
- r2 日志与脚本：`evidence-r2/`
- r1 全量报告与证据：`REPORT.md`、`evidence/`
