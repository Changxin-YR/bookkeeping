# FB-R-v1-01

STATE: RESOLVED in v2
severity: BLOCKER

## Evidence
The v1 design leaves several financial and isolation invariants dependent on undocumented service-layer behavior. The most urgent gaps are missing transaction-row locking for concurrent PUT/DELETE, undefined rollback behavior after manual mutation or deletion, unstable external transaction IDs for repeated refund imports, and user-scoped ownership checks that are not represented in the DDL or import contracts. The detailed evidence and recommendations are in `.collab/reviews/CODEX_REVIEW-v1.md`, especially CR-001 through CR-010 and CR-015.

## Impact
Implementing before these points are resolved can produce cross-user references, balance drift, duplicate or missed imported payments, incorrect refund categorization, and destructive batch rollback behavior. These failures affect the stated financial invariants and acceptance criteria.

## Options
1. Amend design v1 before implementation and add the required invariants and conflict states to the API contract.
2. Narrow v1 behavior explicitly, for example by forbidding edits to committed import rows until rollback, if the product accepts that constraint.
3. Proceed without design changes and accept that the current acceptance criteria cannot be guaranteed.

## Recommendation
Use the detailed review as the change list. Resolve all BLOCKER and MAJOR items, then resubmit a new design version for review before implementation.
