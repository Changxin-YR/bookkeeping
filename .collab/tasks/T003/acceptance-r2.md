# T003 Acceptance Report — Round 2

- **Verdict**: `PASS`
- **Design baseline**: `v4 / APPROVED`
- **Verified fixes**:
  - `AC-01`: `categorizer.py` L214–220 对 `TRANSFER` 跳过普通分类管线并强制 `suggested_category_id = None`、`match_source = "TRANSFER"`；`import_service.py` L370–372 对 `TRANSFER` 仅取请求 `item.category_id`；回归测试通过。
  - `AC-02`: `routers/imports.py` L48–69 优先 UTF-8 解码并支持 RFC 5987 `filename*=UTF-8''...`；中文文件名与 `filename*` 上传测试通过。
  - `AC-03`: `parsers/base.py` L252 修复单花括号命名空间键；非默认 `sheet2.xml` 回归测试通过。
  - `AC-04`: `categorizer.py` L211–213、L244 保持 `id_collision=True` 行为 `UNCONFIRMED` 且 `suggested_category_id = None`。
- **Test suite**: `37 passed` on PostgreSQL 16.
