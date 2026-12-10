# QA-v1 r3 证据索引

| 文件 | 内容 |
| :--- | :--- |
| `logs/.qa_large_test2.log` | 5,000 行预览 200、提交 500 |
| `logs/raw_error_causes.txt` | `number of parameters ... 65535`、`StringDataRightTruncation` |
| `logs/.qa_note_rollback_test.log` | 仅改备注后 rollback 200 / 删除 2 条 |
| `logs/.qa_archive_edges_final.json` / `.log` | 归档账户映射、退款回溯归档分类（4/4 复现） |
| `logs/.qa_pie_test.log` | 空月份往返后 pie canvas=0 |
| `screenshots/.qa_pie_after_empty.png` | 空白环形图截图 |
| `logs/.qa_duplicate_test.log` | POST 后账户刷新失败，重试产生 2 条流水 |
| `logs/.qa_validate_http.log` | 生产构建拒绝 `http://10.0.2.2` |
| `logs/.qa_longfield_test.log` | 5 类超长字段均 500 |
| `logs/.qa_trend_test.log` | 趋势跨年 6/12 个月通过 |
| `logs/.qa_overflow_test.log` | `2**63` 金额/期初 500 |
| `logs/.qa_equal_refund_test2.log` | 等额退款 collision_count=2 |
| `logs/.qa_state_check.log` | 测试后账户/分类/流水状态 |
| `logs/.qa_alembic_check.log` | `alembic check` 48 条 Detected |
| `logs/.qa_final_invariant.log` | 最终余额恒等式与统计一致 |
| `scripts/` | 对应复现脚本（pie/duplicate/redirect/http 校验） |

> D-04 的原始证据在 `../evidence-r2/logs/archived_parent_edit.log`。
