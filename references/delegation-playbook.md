# 8-Stage Delegation Playbook & Model Tiering

High-tier models should spend tokens ONLY on **requirement alignment, architecture boundaries, and high-risk final approval**.

## 8-Stage Delegation Matrix

| Stage | Anti-Pattern (Expensive) | Target Delegation | Handoff Contract |
|---|---|---|---|
| 1. Codebase scouting | Main model runs 20+ `read_file` calls | `research(Model="flash")` or subordinate `--mode plan` | Return `<=500 tok` anchor card (`file:line`, symbols, call chain) |
| 2. Spec drafting | Main model writes full boilerplate specs | Main model writes 30-line ADR/REQ skeleton -> `flash` expands templates | Main model checks `REQ<->TC` & Non-Goals |
| 3. Pre-dispatch ceremony | 3-4 turns of `models`/`bindings`/`list`/`history` | Single `dispatch send` auto-preflight | Zero extra LLM turns |
| 4. Background wait | `manage_task(status)` / `schedule` polling | Event wakeup + script `--idle-timeout` watchdog | Zero polling turns; dispatch at low context (`<50k`) |
| 5. Small fixes & scripts | Main model bypasses paired-doc gate and edits code directly | Tier-1 `--quick-fix --verify-cmd` (<30 lines / single file) or `flash` | No dual-doc friction; mandatory verify command |
| 6. Test re-runs | Verbose `pytest` dumped into main context | `pytest -q --tb=short` or `flash` verifier | 1-line PASS or `<=30` lines failing stack |
| 7. Diff review | Main model reads full diff + re-reads files | `git diff --stat` + `flash` mechanical pre-audit | Main model reviews only flagged high-risk hunks |
| 8. Subagents | `invoke_subagent` with default `inherit` | Explicitly pass `flash_lite` (search/clean) or `flash` (research/browser/pre-audit) | Never leave `Model` unset on routine subagents |

## Model & Thinking Tiering
- **High / xHigh**: Architecture design, subtle cross-layer bugs, high-risk final code approval.
- **Medium**: Routine orchestration, dispatching, standard docs/config updates, normal Q&A.
- **Flash / Flash-Lite**: Exploration, browser automation, log filtering, mechanical diff/test pre-audit.
- **Subordinate Workers (`aispot-ds` / `gpt-6.2-sol`)**: All source implementation, tests, refactoring, and Tier-1 quick fixes.
