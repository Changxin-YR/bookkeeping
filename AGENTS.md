<!-- gemini-codex-team:begin -->
## Gemini × Codex collaboration (for Codex)

This project uses a document handoff in `.collab/` (see `.collab/README.md`).

- Gemini (Antigravity) owns product design: `.collab/design/current/` (PRD, UI_SPEC, DESIGN_SYSTEM, PAGE_STRUCTURE, TECH_SPEC, API_SPEC, ACCEPTANCE_CRITERIA).
- Codex owns engineering: code, tests, technical feedback.
- Before any work, read `.collab/state.json` → `design.current_version` / `design.status`, and `.collab/design/current/VERSION.json`. Implement only when status is `APPROVED`.
- Never implement from `.collab/design/history/` (old snapshots). Never edit `.collab/design/`, `.collab/decisions/`, `.collab/state.json`.
- Disagree in writing: create `.collab/feedback/FB-<task>-<nn>.md` (STATE: OPEN, severity, evidence, impact, options, recommendation). Do not silently change product behaviour or visuals.
- No `git commit/push/reset --hard/checkout --/clean/stash`. No secrets in files.
- If you are started directly by the user (Codex app/CLI) rather than by Gemini, still follow these rules and write your report to `.collab/tasks/<task>/` as `summary-manual-<nn>.md`.
<!-- gemini-codex-team:end -->
