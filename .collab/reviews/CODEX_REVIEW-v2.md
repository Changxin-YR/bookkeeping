# CODEX_REVIEW-v2 — Round-2 Pre-Review

- Review date: 2026-12-08
- Design version: `v2`
- Design status at review time: `IN_REVIEW`
- Review mode: read-only review. No business code or design source was modified.
- Reviewed sources: `.collab/state.json`, `.collab/decisions/DECISIONS.md` v1 → v2, `.collab/design/current/ VERSION.json`, `TECH_SPEC.md`, `API_SPEC.md`, `PRD.md`, `UI_SPEC.md`, `ACCEPTANCE_CRITERIA.md`, `PAGE_STRUCTURE.md`, `DESIGN_SYSTEM.md`, and `CODEX_REVIEW-v1.md`.

## Executive summary

v2 closes most of the original review findings. The DDL was executed against PostgreSQL 16.14. The composite foreign keys, stored generated columns, and column-list form of `ON DELETE SET NULL` all parse and create successfully. A runtime smoke test also confirmed that deleting a referenced transaction nulls only `refund_of_transaction_id`, while deleting a user cascades its tenant data.

Three original items are still incomplete. `CR-006` does not define a realizable same-batch refund reference path. `CR-013` remains contradictory between the budget API/technical specification and the budget UI. `CR-021` adds file and row limits but still does not define a parser timeout or concurrency boundary.

The revision also introduces additional contract gaps. The refund foreign key checks same-user row existence without enforcing refund semantics. `transactions.import_staging_id` is declared as an unconstrained `BIGINT`, and the documented same-batch staging refund path cannot populate the declared transaction foreign key. The backup acceptance requirement asks for restore verification, while the technical specification only generates and retains a compressed dump.

## CR-001 to CR-021 closure table

| Issue | Status | Round-2 verification |
| :--- | :--- | :--- |
| CR-001 | RESOLVED | `user_id` was added to staging rows. User-owned targets expose `(user_id, id)` uniqueness, business references use composite foreign keys, and commit validation requires same-user and same-batch rows. A separate lineage gap is recorded as CR-023. |
| CR-002 | RESOLVED | Single-row `PUT` and `DELETE` lock the target transaction before locking affected accounts in ascending order. Rollback locks batch, member transactions, then accounts in the documented order. |
| CR-003 | RESOLVED | Imported rows carry `import_staging_id` and an immutable financial fingerprint. Rollback compares member count and fingerprints and rejects the whole operation with `409 BATCH_MUTATED`. The missing staging foreign key is recorded as CR-023. |
| CR-004 | RESOLVED | Idempotency records bind `(user_id, scope, idem_key)` to a request hash and response snapshot, retain records for seven days, and define replay and payload-conflict behavior. Commit replay is required. Rollback replay is defined when the original key is supplied. |
| CR-005 | RESOLVED | Stable namespaced IDs use `PAY:`, `TRANSFER:`, `REFUND:` and deterministic hash fallbacks. File order suffixes were removed. Same-file collisions are surfaced as `id_collision` for confirmation. |
| CR-006 | STILL_OPEN | Platform row classification and parent external IDs are explicit, but the documented “same-batch `EXPENSE` staging row” path has no representable target field. `suggested_refund_of_id` references formal `transactions`, while a same-batch expense is still only an `import_staging_rows` row. See CR-023. |
| CR-007 | RESOLVED | The parser specification now contains per-platform required and optional column aliases and supports XLSX `datetime`, `date`, Excel serial values, and offset-bearing strings. |
| CR-008 | RESOLVED | Decimal conversion rejects values whose amount in cents is not an integer, rejects invalid or negative input, reports the row and raw value, and removes zero-value rows as invalid. |
| CR-009 | RESOLVED | Single-sided payment mappings and two-sided transfer mappings are separate tables. Transfer keys include source, normalized transaction kind, payment method, and counterparty. |
| CR-010 | RESOLVED | Commit rows are the complete decision set for the batch. The API requires ownership, completeness, type compatibility, archive checks, transfer bilateral fields, and all-or-nothing rollback on validation failure. |
| CR-011 | RESOLVED | PostgreSQL generated columns and composite foreign keys enforce category level and flow direction for parent categories, transactions, rules, and budgets. The DDL was executed successfully on PostgreSQL 16.14. |
| CR-012 | RESOLVED | Transaction references remain `RESTRICT`. Rule, mapping, and budget references use `CASCADE`. API behavior explicitly rejects accounts with transactions, categories with transactions, and L1 categories with children. |
| CR-013 | STILL_OPEN | Total account balance and historical aggregation include archived resources, but `UI_SPEC.md` §6 lists only unarchived expense L1 categories while `API_SPEC.md` §7 and `TECH_SPEC.md` include archived categories with budget or usage. See CR-024. |
| CR-014 | RESOLVED | Preview batches have a 24-hour TTL, an explicit abandon endpoint, an expiry error, and cleanup behavior. Preview duplicate flags are advisory and commit-time uniqueness is authoritative. |
| CR-015 | RESOLVED | `TransactionScope` defines month boundaries, bilateral account filtering, archive inclusion, and pre-pagination aggregates for transactions, monthly statistics, trends, and budgets. |
| CR-016 | RESOLVED | Budget field names and L1 expense constraints align. `amount_cents: null` deletes atomically, copy-previous is fixed to `REPLACE`, and the `UNSET` and negative-net-expense formulas are explicit. |
| CR-017 | RESOLVED | JWT claims, issuer, expiration, 30-second leeway, default 30-day lifetime, startup secret validation, login expiry fields, and distinct 401 codes are specified. |
| CR-018 | RESOLVED | Web, emulator, physical-device debug, and release HTTPS rules are specified. Android network security files, CORS origins, and atomic `serverUrl` token clearing are included. |
| CR-019 | RESOLVED | The error envelope always contains `code`, `message`, and `detail`. The registry includes preview, idempotency, batch mutation, archive, resource, import, and budget conflict codes used by the UI state machine. |
| CR-020 | RESOLVED | User regex support was removed. Stable substring ordering, a versioned labeled benchmark, and a reproducible accuracy denominator are defined. Merchant memory is explicitly merchant-level. |
| CR-021 | STILL_OPEN | The 10 MB file cap, 10,000-row cap, streaming CSV reader, and rollback-on-parse-failure are defined. Parser timeout, cell-count, and concurrent-upload boundaries remain unspecified. |

## New issues found in v2

### CR-022 Refund association foreign key does not enforce refund semantics

- Severity: MAJOR
- Location: `TECH_SPEC.md` §3 `transactions.refund_of_transaction_id` and its foreign key at lines 163 and 189–190, the transaction `CHECK` at lines 178–182, `import_staging_rows.suggested_refund_of_id` at lines 221 and 228, and the commit behavior in `API_SPEC.md` §6.
- Evidence: The composite foreign key proves only that the target row has the same `user_id` and exists. It does not require the source row to have `tx_type = 'REFUND'`, does not require the target row to have `tx_type = 'EXPENSE'`, and does not prevent a self-reference. The transaction `CHECK` does not mention either refund-reference column. The staging suggestion has the same target-type gap.
- Impact: A direct SQL write or a future write path can link an income, transfer, or another refund as the parent of a refund, or create a self-link. The resulting refund graph can contradict the parser rule and make audit and category inheritance non-deterministic.
- Recommendation: Add API/service validation for source and target types and reject self-links. Add an explicit self-reference check. If the database must enforce the target type, use a typed parent relation or a narrowly scoped constraint trigger because a regular foreign key cannot constrain a referenced row by `tx_type`. Define the same rule for `suggested_refund_of_id`.

### CR-023 Import staging lineage and same-batch refund linkage are not representable

- Severity: MAJOR
- Location: `TECH_SPEC.md` `transactions.import_staging_id` at line 165, `import_staging_rows` at lines 200–229, and the same-batch refund path in §4.3 line 390. Related commit behavior is in `API_SPEC.md` §6 lines 232–256.
- Evidence: `transactions.import_staging_id` is an unconstrained `BIGINT` and has no composite foreign key to `(user_id, import_staging_rows.id)`. At the same time, `suggested_refund_of_id` is declared as a foreign key to formal `transactions`, but §4.3 says it can be filled from an `EXPENSE` staging row before formal transactions exist. The commit contract does not define a two-pass resolution or a deterministic insertion order that converts that staging reference into `refund_of_transaction_id`.
- Impact: Formal rows can carry a nonexistent or cross-batch staging ID, weakening rollback provenance and auditability. A file containing an original expense and its refund can lose the required `refund_of_transaction_id` or fail at commit even though AC-IMP-03 requires that association to persist.
- Recommendation: Add `UNIQUE (user_id, id)` to staging rows and a composite lineage foreign key from transactions. Add a separate `suggested_refund_of_staging_id`, or resolve by `parent_external_tx_id` during a documented two-pass commit that inserts parents before refunds. Specify staging-row retention and deletion behavior after commit.

### CR-024 Budget archive behavior contradicts between API and UI

- Severity: MAJOR
- Location: `API_SPEC.md` §7, `TECH_SPEC.md` §4.4, and `UI_SPEC.md` §6 line 82.
- Evidence: The API and technical specification return all enabled expense L1 categories plus archived L1 categories with current usage or a budget. The UI specification says the budget list contains all unarchived expense L1 categories and gives no archived label, read-only state, or clear-budget action.
- Impact: An archived category with a budget or current spending can appear in API results while being hidden from the budget page. Users may be unable to inspect or clear an existing budget, and client rendering cannot implement one stable contract.
- Recommendation: Align the UI with the API. Show archived categories when they have a budget or current usage, label them as archived, and define whether editing and clearing remain available. Add the chosen behavior to AC-STAT-04.

### CR-025 Backup acceptance requires restore verification that the technical task does not specify

- Severity: MAJOR
- Location: `ACCEPTANCE_CRITERIA.md` AC-SYNC-03, `TECH_SPEC.md` §5.3, and task T006 in `TECH_SPEC.md` §6.
- Evidence: AC-SYNC-03 requires a non-empty compressed `pg_dump` backup and a recoverability verification. The technical specification only runs `pg_dump`, gzip, retention cleanup, and expired-data cleanup. T006 says to exercise `backup.sh` but does not include a restore smoke test or failure condition.
- Impact: The backup job can report success while producing an archive that cannot be restored. The data-recovery acceptance criterion cannot be executed consistently from the current task boundary.
- Recommendation: Add a restore smoke test to `backup.sh` or to the T006 verification procedure. Define an isolated restore target, decompression and `pg_restore` steps, a nonzero failure result, and cleanup of the temporary restore target. Keep the existing retention and cleanup checks.

## PostgreSQL 16 DDL and runtime check

- The complete DDL in `TECH_SPEC.md` was executed on PostgreSQL 16.14 with `ON_ERROR_STOP=1`. All tables and indexes were created successfully.
- `GENERATED ALWAYS AS (...) STORED` expressions used for category levels and flow markers are accepted by PostgreSQL 16 and are valid for the declared unique and foreign-key structure.
- `ON DELETE SET NULL (refund_of_transaction_id)` and the three staging suggestion forms are accepted by PostgreSQL 16. A delete of the referenced transaction set only the selected reference column to `NULL` and preserved `user_id`.
- Composite tenant foreign keys rejected cross-user references in the tested shape. A user deletion also cascaded tenant rows successfully in the tested schema.
- The DDL has no PostgreSQL 16 syntax blocker. The semantic foreign-key gaps are recorded in CR-022 and CR-023.

## T001–T006 construction boundary review

| Task | Result | Review |
| :--- | :--- | :--- |
| T001 | CLEAR WITH DEPENDENCY | Owns base schema, migrations, JWT/CORS, accounts, categories, and seed. It must expose the composite-key and archive/delete test fixtures required by T002 and T003. |
| T002 | CLEAR WITH DEPENDENCY | Owns ledger CRUD, transaction locking, idempotency, shared scope, statistics, and budgets. It depends on T001 schema and should include the CR-022 refund-reference validation once clarified. |
| T003 | CLEAR WITH DEPENDENCY | Owns both parsers, categorization, mappings, preview, commit, and rollback. The same-batch refund resolution and staging lineage in CR-023 must be made explicit before implementation. |
| T004 | CLEAR | Owns shared frontend foundation, authentication, mobile record flow, transaction list, and form preservation. |
| T005 | CLEAR WITH CONTRACT FIX | Owns desktop import and review UI, dashboard drill-down, budgets, accounts, and categories. It overlaps T003 only at the API boundary, which is acceptable, but the archived-budget behavior in CR-024 must be resolved. |
| T006 | INCOMPLETE | Owns Android build security and deployment backup. It needs the restore smoke test required by AC-SYNC-03 and the parser/upload limits from CR-021 must have an implementation owner before this task is closed. |

## Review conclusion

`v2` is not approvable for implementation as written. The PostgreSQL 16 syntax itself is sound, but the unresolved original items and the new MAJOR contract gaps require a design revision before construction.

STATUS: CHANGES_REQUESTED
