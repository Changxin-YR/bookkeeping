# summary-manual-01 — QA 全量测试（用户直接发起）

- 时间：2026-12-09 14:00 ~ 14:20（Asia/Shanghai）
- 执行者：Codex/DSH（手动发起，非 Gemini 派发）
- 状态：**CONDITIONAL PASS**（核心功能通过；3 个缺陷，2 个 P2）
- 代码改动：无。仅新增 QA 脚本、夹具、日志和本报告；未修改 `.collab/design/`、`.collab/decisions/`、`.collab/state.json`，未执行 git commit/push。

## 结果

| 套件 | 结果 |
| :--- | :--- |
| 后端 pytest | 37/37 |
| 前端 vitest | 10/10 |
| 前端 typecheck/build | 通过 |
| API E2E（真实 HTTP+PG） | 443/443 |
| UI E2E（Chrome，桌面+移动） | 158/159（唯一失败 = D-01） |
| 最终一致性审计 | 66/66 |
| Docker Compose/nginx | 10/10 |
| 备份 + 隔离恢复 + cleanup | 通过 |
| Docker 镜像构建 | 通过 |

## 缺陷

1. **D-01（P2）**：过期/非法 Token 或网络错误时，`TransactionsPage.vue:132-135`、`ImportsPage.vue:312-318`、`DashboardPage.vue:178-182` 的 `onMounted` 未捕获 `ApiError`，控制台出现未处理 Promise 异常。跳转/清理本身正常，无数据损坏。
2. **D-02（P2）**：一级分类停用、子分类仍启用时，导入预览仍会用该子分类自动归类（`match_source=PLATFORM_MAP`），提交才返回 `422 ARCHIVED`。`backend/app/services/categorizer.py` 只检查子分类 `is_archived`，未检查父分类。
3. **D-03（P3）**：`RecordPage.vue:190-195` 用全局“最新 200 条”查找编辑目标；超过 200 条后旧流水会提示“未找到该笔流水”。建议增加 `GET /transactions/{id}`。

## 未执行

- Android APK/模拟器、真机软键盘/刘海屏/物理返回键/飞行模式（无 Android SDK/模拟器）。
- ECharts 饼图扇区坐标点击（用分类列表按钮走同一下钻处理函数验证）。
- Bash 脚本原样执行（宿主无 Bash/WSL）；backup/restore 核心命令在容器内等价验证。
- 真实多副本导入 429（当前单 worker + pytest monkeypatch 覆盖）。

## 证据

- 详细报告：`REPORT.md`
- API/UI/审计/Compose 日志与截图：`evidence/`
- 可复跑脚本：`evidence/scripts/`
