# QA-v1 r4 证据索引

| 文件 | 内容 |
| :--- | :--- |
| `logs/.qa2_legacy_rollback.log` | 旧批次 8 在新代码下 rollback 409 BATCH_MUTATED |
| `logs/.qa_legacy_hash.log` | 旧 stored fingerprint 与新 hash 不一致 |
| `logs/.qa2_large_commit.log` | 5,000/10,000 行预览、提交、撤销耗时（10k rollback 18.2s） |
| `logs/.qa2_note_rollback.log` | 新批次仅改备注 → rollback 409；改回后成功 |
| `logs/.qa2_archive_fix_clean.json` / `.log` | R3-03/R3-04 归档账户/退款分类 6/6 |
| `logs/.qa2_pie_test.log` | R3-05 空月份往返后饼图恢复 |
| `logs/.qa2_duplicate_test.log` | R3-06 刷新失败后仅 1 条流水 |
| `logs/.qa2_validate_http_default.log` | 默认构建拒绝 http://10.0.2.2 |
| `logs/.qa2_validate_http_flag.log` | 设置 VITE_ALLOW_CLEARTEXT_HTTP 后通过校验（随后网络失败） |
| `logs/.qa2_d04_test.log` | R3-09 归档父分类编辑回显 |
| `logs/.qa2_pagination_test.log` | 分页正常；第 2 页筛选后空列表（R4-04） |
| `logs/.qa2_delete_test.log` | 账户确认/弹窗错误正常；分类删除无确认（R4-06） |
| `logs/.qa2_redirect_test.log` | redirect `//` 与未知路由兜底正常 |
| `logs/.qa2_longfield_test.log` | 超长字段 200；同前缀长 ID 静默导入 1/跳过 1（R4-05） |
| `logs/api_e2e.json` / `ui_e2e.json` / `integrity.json` | 443/443、159/159、66/66 |
| `logs/pytest_r4.log` / `vitest_r4.log` / `typecheck_r4.log` / `build_r4.log` | 基线验证 |
| `screenshots/.qa_pie_after_empty.png` | 饼图恢复截图 |
| `scripts/` | 本轮复现脚本 |

> 说明：R3-13~R3-17 的原始证据仍在 `../evidence-r3/`；R4-01 是本轮最关键的升级回归。
