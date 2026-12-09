# .collab — Gemini × Codex handoff folder

| Path | Owner | Purpose |
|---|---|---|
| `state.json` | collab.ps1 | Single source of truth: current design version + status, tasks, Codex session ids, log |
| `design/current/` | Gemini | The ONLY design Codex may implement. `VERSION.json` = version + status |
| `design/history/vN/` | collab.ps1 | Immutable snapshots taken on submit/approve. Old ones get `!SUPERSEDED.md` |
| `reviews/CODEX_REVIEW-vN.md` | Codex | Design pre-review of version vN |
| `decisions/DECISIONS.md` | Gemini | Per-issue decision (accept / modify / reject / needs user) + version notes |
| `feedback/FB-*.md` | Codex | Problems found during implementation (`STATE: OPEN` → Gemini sets `STATE: RESOLVED in vN`) |
| `tasks/<id>/` | both | `task.md` (Gemini), `run-NN-*-prompt.md`, `log-NN-*.txt`, `summary-NN-*.md` (Codex), `acceptance-rN.md` (Gemini), `evidence/` (diff, files, tests, screenshots), `REPORT.md` |
| `CHANGELOG.md` | collab.ps1 | Human-readable timeline |

Design status: `DRAFT → IN_REVIEW → (CHANGES_REQUESTED → bump → DRAFT …) → APPROVED`; a newer version marks the old one `SUPERSEDED`.
Task status: `PLANNED → IN_PROGRESS → PENDING_ACCEPTANCE | BLOCKED_BY_DESIGN → REWORK → … → DONE` (`FAILED_RUN` = Codex process error).

Resume after interruption: run `collab.ps1 status -Project <root>` and read the latest files listed in the log.
