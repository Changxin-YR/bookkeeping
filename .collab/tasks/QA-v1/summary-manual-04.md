# summary-manual-04 — R3 修复复核

- 时间：2026-12-09 14:56 ~ 15:10（Asia/Shanghai）
- 对象：`5b64b00 fix: resolve QA R3-01..R3-12 and add .dockerignore`
- 结论：**主要修复通过；但存在 1 个 P1 升级回归、2 个 P2 残留、4 个 P3 新问题，以及 R3-13~R3-17 未处理。**
- 源码改动：无；仅新增复核证据。

## 回归结果

| 套件 | 结果 |
| :--- | :--- |
| 后端 pytest | 37/37 |
| 前端 vitest | 10/10 |
| typecheck/build | 通过 |
| API E2E | 443/443 |
| UI E2E | 159/159 |
| 一致性审计 | 66/66 |
| Docker 镜像构建 | 通过 |

## R3 关闭情况

- **已修复/验证**：R3-03、R3-04、R3-05、R3-09、R3-12；R3-06 主场景；R3-02 新批次；R3-01 API 5k/10k。
- **部分修复**：R3-07（默认构建仍拒绝 HTTP）、R3-08（500 消除但截断有副作用）、R3-10（分页器可用但筛选不重置页码）、R3-11（账户确认已加、分类未加）、R3-18（`.dockerignore` 位置无效）。
- **仍未处理**：R3-13 ~ R3-17。

## 新增/残留问题

| ID | 级别 | 问题 |
| :--- | :--- | :--- |
| **R4-01** | **P1** | 升级回归：`hash_row` 增加 merchant/note/refund_of 后，旧批次的 `import_fingerprint` 与新算法不匹配，升级前已提交批次全部返回 409，无法整批撤销。 |
| **R4-02** | **P2** | 10,000 行撤销后端 18.2s，但前端 `confirmRollback` 默认 15s 超时；10,000 行提交 25.1s 接近 30s 上限。 |
| **R4-03** | **P2** | Android Debug HTTP 仅支持 `VITE_ALLOW_CLEARTEXT_HTTP=true` 且未写入 README/build 脚本；默认构建仍拒绝 HTTP，`androidScheme` 仍 https（mixed content），CORS 缺 `http://localhost`。 |
| R4-04 | P3 | 第 2 页应用筛选后页码未重置，列表为空且页码控件消失（93 条→筛选退款 4 条时复现）。 |
| R4-05 | P3 | 超长 external_tx_id 被截断到 160；两个仅尾部不同的 ID 提交时 `imported_rows=1, skipped_rows=1`，静默丢一条，无冲突提示。 |
| R4-06 | P3 | 分类删除仍无二次确认（账户已加）；空名称仍静默返回。 |
| R4-07 | P3 | 根目录 `.dockerignore` 对 `frontend`/`backend` build context 不生效；前端 context 仍约 227MB。 |

## 最优先

1. **R4-01**：旧批次撤销必须兼容旧 hash 或迁移 fingerprint，否则升级后历史批次无法撤销。
2. **R4-02**：撤销/提交显式提高 timeout（建议 60s），并评估 nginx 30s。
3. **R4-03**：给 debug 构建脚本设置 cleartext 开关、调整 androidScheme/CORS、更新 README。
4. **R4-04 ~ R4-07**：页码夹取、ID 截断策略、分类删除确认、per-context `.dockerignore`。

完整详情与证据见 `REPORT-r4.md`、`evidence-r4/`。
