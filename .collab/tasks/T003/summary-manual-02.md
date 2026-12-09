# T003 Rework Summary — Manual Round 2

## Design gate

- Design baseline `v4`
- Design status `APPROVED`
- Acceptance input `.collab/tasks/T003/acceptance-r1.md`

## Implemented fixes

- AC-01
  - `categorizer.py` skips the regular category pipeline for `TRANSFER` rows.
  - Non-collision transfer rows force `suggested_category_id = None` and `match_source = "TRANSFER"`, including unmapped transfers whose text matches a keyword rule.
  - `import_service.py` uses only the request `category_id` for transfer rows, so a transfer commit cannot inherit a staging category suggestion.
  - Added a preview-to-commit regression test with an unmapped transfer containing the keyword `信用卡还款`.
- AC-02
  - `_multipart_parts` decodes header lines with UTF-8 first and falls back to Latin-1 on decode failure.
  - RFC 5987 `filename*=UTF-8''...` values are decoded with `urllib.parse.unquote`.
  - Added integration coverage for `微信支付账单(202603).xlsx` and RFC 5987 filename headers.
- AC-03
  - Fixed the XLSX relationship attribute lookup in `parsers/base.py` to use the single-brace namespace key.
  - Added a regression test that rewrites the fixture to use `sheet2.xml` and verifies preview parsing.
- AC-04
  - Collision rows retain `match_source = "UNCONFIRMED"` and `suggested_category_id = None` through categorization, including collision refunds and transfers.
  - Added a regression test where colliding rows also match a keyword rule.

## Verification

- Targeted regression run
  - `.venv\Scripts\python.exe -m pytest -q tests/test_t003.py -k "utf8_and_rfc5987 or non_default_sheet or unmapped_transfer or collision_rows"`
  - Result `4 passed`
- Full suite run
  - `.venv\Scripts\python.exe -m pytest -q`
  - Result `37 passed, 4 warnings in 19.00s`
- The repository default database URL uses port `55432`, which was not listening in this environment. The tests were run against the healthy project PostgreSQL container on `localhost:15432` through a temporary `DATABASE_URL` environment variable. No project configuration file was changed.
- The test run emitted existing deprecation warnings from Starlette, FastAPI lifecycle events, and Alembic configuration. No test failed because of these warnings.

STATUS: READY_FOR_ACCEPTANCE
