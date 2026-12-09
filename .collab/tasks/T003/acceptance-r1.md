# T003 Acceptance Report — Round 1

- **Verdict**: `FAIL`
- **Design baseline**: `v4 / APPROVED`
- **Inspected files**:
  - `.collab/tasks/T003/summary-manual-01.md`
  - `backend/app/parsers/base.py`, `wechat.py`, `alipay.py`
  - `backend/app/services/categorizer.py`, `import_service.py`
  - `backend/app/routers/imports.py`

## Summary
整体架构、两阶段提交、余额联动、防篡改整批撤销和 33 个测试用例质量很高；但在独立代码审计中发现 **2 个 BLOCKER、1 个 MAJOR、1 个 MINOR** 会在真实中文微信/支付宝账单导入时触发故障，需返工修复后复验。

## Findings to Fix (Rework)

### AC-01 [BLOCKER] `TRANSFER` 行错误执行普通分类管线，导致未映射转账提交时 422 失败
- **Location**: `backend/app/services/categorizer.py` L210–229；`backend/app/services/import_service.py` L370–380
- **Evidence**: `categorizer.py` L211 仅排除了 `REFUND`（`if row.tx_type != "REFUND"`），导致 `TRANSFER` 行也会运行 `_apply_regular_category` 并可能被写入非空的 `suggested_category_id`（例如含关键词的“信用卡还款”“提现”等）。当该转账行未命中 `transfer_mappings` 时，前端/调用方在 `commit` 提交 `category_id: null`，`import_service.py` L370 回退到 `staging.suggested_category_id` 非空值，随即触发 L378 `转账不能指定分类`（422 `FORBIDDEN`）。
- **Expected**:
  1. `categorizer.py` 对 `TRANSFER` 行完全跳过普通分类管线，强制 `suggested_category_id = None`、`match_source = "TRANSFER"`；
  2. `import_service.py` 对 `TRANSFER` 行在 `commit` 时忽略/强制 `category_id` 不从 `suggested_category_id` 回退（仅校验请求中 `item.category_id` 为 `None`）；
  3. 补充集成测试：未建立转账映射的 `TRANSFER` 行（含可命中关键词的商户/说明）经 `preview` $\rightarrow$ `commit(category_id=null, account_id=A, to_account_id=B)` 成功入库。

### AC-02 [BLOCKER] multipart 解析器使用 `latin-1` 解码请求头，真实中文账单文件名乱码
- **Location**: `backend/app/routers/imports.py` L46–56
- **Evidence**: L47 `line.decode("latin-1")` 会把浏览器上传的 UTF-8 中文文件名（如 `微信支付账单(202603).xlsx`）解码为乱码，且未处理 RFC 5987 的 `filename*=UTF-8''...` 形式。
- **Expected**: 优先使用 `utf-8` 解码 header 行（失败再回退 `latin-1`），并支持 `filename*=UTF-8''<percent-encoded>`（用 `urllib.parse.unquote` 还原）；补充集成测试上传含中文文件名的微信 `.xlsx` 与 RFC 5987 `filename*` 头部，验证返回的 `filename` 原样正确。

### AC-03 [MAJOR] XLSX 非默认 sheet 名回退逻辑存在双花括号笔误
- **Location**: `backend/app/parsers/base.py` L252
- **Evidence**: 非 f-string 字符串写了 `"{{http://schemas.openxmlformats.org/officeDocument/2006/relationships}}id"`，永远无法匹配 `r:id` 属性，导致工作表路径非 `xl/worksheets/sheet1.xml` 的 XLSX 解析失败。
- **Expected**: 改为单花括号 `"{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"`。

### AC-04 [MINOR] 碰撞行（`id_collision=True`）的 `match_source` 在归类阶段被覆盖
- **Location**: `backend/app/services/categorizer.py` L210–256
- **Evidence**: `mark_collisions` 已将同文件碰撞行标为 `match_source = "UNCONFIRMED"`，但随后 `categorizer.py` 会将其覆盖为 `KEYWORD_RULE`/`PLATFORM_MAP`。
- **Expected**: 对 `row.id_collision == True` 的行，保持 `match_source = "UNCONFIRMED"` 与 `suggested_category_id = None`，确保预览页将其置顶提示人工处理。
