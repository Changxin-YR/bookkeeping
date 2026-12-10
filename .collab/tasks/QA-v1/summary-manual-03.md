# summary-manual-03 — 增量深度审查（R3）

- 时间：2026-12-09 14:37 ~ 14:52（Asia/Shanghai）
- 对象：`652b9c2` 之后的边界/异常/规模/Android/部署复查
- 状态：**核心回归通过；发现 7 个新缺陷（1 个 P1、6 个 P2）+ 11 个 P3/加固项**
- 源码改动：无；仅新增证据与报告。

## 新缺陷（需要修复）

| ID | 级别 | 问题 | 证据 |
| :--- | :--- | :--- | :--- |
| R3-01 | **P1** | 5,000 行合法账单提交 500：`number of parameters must be between 0 and 65535`；约 3,850 行以上不可导入（宣称 10,000） | `.qa_large_test2.log`、`raw_error_causes.txt` |
| R3-02 | **P2** | 整批撤销漏检备注/商户/退款关联修改；只改备注后 rollback 仍 200 并删除 2 条 | `.qa_note_rollback_test.log` |
| R3-03 | **P2** | 归档账户仍被支付方式/转账映射回填；预览建议归档账户，提交 422 | `.qa_archive_edges_final.json` |
| R3-04 | **P2** | 退款回溯建议已归档分类；提交 422 | `.qa_archive_edges_final.json` |
| R3-05 | **P2** | 空月份往返后 Dashboard 环形图永久空白（canvas 0） | `.qa_pie_test.log`、截图 |
| R3-06 | **P2** | 保存成功后账户刷新失败，重试生成重复流水（2 条 11.11） | `.qa_duplicate_test.log` |
| R3-07 | **P2** | Android Debug APK 实际禁止 HTTP 10.0.2.2/局域网（`import.meta.env.DEV` 为 false + mixed content） | `.qa_validate_http.log` |

## P3 / 加固项

- R3-08 超长商户/商品/交易号等导致预览 500（StringDataRightTruncation）。
- R3-09 D-04 遗留：归档父分类的子分类编辑页分类空白（保存不丢分类）。
- R3-10 流水列表固定 100 条、下钻 200 条，无分页。
- R3-11 账户/分类删除无确认；账户弹窗错误被遮罩挡住。
- R3-12 `?redirect=//...` 空白页；无 404 兜底路由。
- R3-13 登录无限流、Nginx 无安全头、备份未加密、Android allowBackup、JWT 无吊销。
- R3-14 `alembic check` 非零（48 条 Detected，模型/迁移漂移）。
- R3-15 预览同步解析阻塞事件循环；PREVIEW 无上限；429 限流为进程内。
- R3-16 金额/期初 >BIGINT 返回 500（未做上限校验）。
- R3-17 等额部分退款 + 相同商户单号被标记碰撞，无法导入。
- R3-18 主包 1.34MB、无 `.dockerignore`（227MB 上下文）、`user-scalable=no`。

## 仍通过

- pytest 37/37、vitest 10/10、typecheck/build、API 443/443、UI 159/159、一致性 67/67。
- 趋势跨年、GET 单条四类型、备份/Compose、Android Debug/Release 网络安全配置均通过。
- 最终余额恒等式无异常，12 月净支出 == 分类加总。

完整详情与修复建议见 `REPORT-r3.md`，证据见 `evidence-r3/`。
