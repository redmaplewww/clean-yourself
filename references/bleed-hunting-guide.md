# AI-Led Token Bleed Hunting Guide

Scripts measure known counters; **your job as the auditing AI** is to follow the evidence and expose subtle, workflow-specific leaks that static scanners cannot predict.

## Hunt 1 · Static Injection Tax ("Opening Tax")
Inspect your own system prompt plus the user's global/project rule & config files:
- **Zombie Skills**: Skills installed globally that had 0 usage over the last 14–30 days. Ask: *"Should these be cold-archived with an index instead of paying per-turn description tax?"*
- **Cross-Agent Duplicates**: Shared `~/.agents/skills/` overlapping with `~/.claude/skills/`, `~/.gemini/config/skills/`, or `plugins/*/skills/` (sometimes injected **twice** into the same prompt!).
- **Always-On Rule Scope Leaks**: Rules for one framework/plugin loaded on every repo (e.g., `alwaysApply: true` in Cursor `.mdc`, plugin `AGENTS.md` in Antigravity, huge global `CLAUDE.md`).
- **Low-ROI MCP Servers**: MCPs exposing 20–250 tools used in <3% of sessions. Recommend on-demand MCP profiles or tool deferral.
- **Verbose Skill Descriptions**: Descriptions >80 tokens stuffed with redundant prose instead of crisp trigger keywords.

## Hunt 2 · Prompt Cache Physics (Often 40%–75% of Full-Price Input!)
Prompt cache reads typically cost ~10% of fresh uncached input. Look for what breaks it:
- **Idle TTL Busts (4–5 min cliff)**: Does the user leave a 150k–400k session waiting on long builds, tests, or external sub-agents? When the agent wakes up after >4 min, it re-prefills the *entire* context at 10x price.
  - *Fix*: Compact or start a low-context (`<30k`) session before long dispatches.
- **Prefix Drift / Dynamic Hook Injection**: Read every active hook (`hooks.json`, `settings.json` hooks). Does any hook inject current timestamps, counters, dynamic status banners, or large `SYSTEM_MESSAGE` payloads into the prompt prefix?
  - *Fix*: Keep prefixes 100% static; emit one-shot notifications only when genuinely triggered.
- **200k Long-Context Pricing Cliff**: Many frontier models double input/output rates at `>=200k` AND evict cache faster.
  - *Fix*: Enforce a 120k soft compaction/new-session boundary.

## Hunt 3 · Outsourcing & Subagent Escape ("Fake Delegation")
Even when a user already outsources coding to cheaper models (Flash / Haiku / Mini / DeepSeek / Codex / ZCode / local LLMs), audit what **still leaks onto the expensive main model**:
1. **Heavy Gate Friction -> Silent Bypass**: Do formal delegation rules require writing 2 long spec docs for every tiny bugfix? If so, the main model subconsciously skips delegation and edits files directly!
   - *Fix*: Split into **Tier-1 Quick-Fix** (`<30 lines` / single file / one-off script: 5-line inline brief + 1 verify command) vs **Tier-2 Full Spec** (features / multi-file refactors).
2. **Main-Model Codebase Scouting**: Is the expensive main model running 20–50 `read_file` calls before writing a spec?
   - *Fix*: Delegate read-only scouting to a cheap subagent (`flash`/`haiku`/`mini`) or subordinate `--mode plan`, returning a `<=500 tok` anchor card (`file:line` + symbols).
3. **Pre-Dispatch Metadata Ceremonies**: Is the main model running 3–4 separate inspection commands (`models`, `list`, `bindings`, `history`) before every dispatch?
   - *Fix*: Collapse into a single auto-preflight dispatch command with compact (`<=800B`) stdout summary.
4. **Subagent `inherit` Leaks**: Are `research`, `browser`, `review`, or helper subagents inheriting the expensive parent model instead of explicitly passing a fast/cheap tier?
5. **Full Diff & Verbose Test Dumps**: Is the main model reading raw 500-line diffs and verbose test logs?
   - *Fix*: Use `git diff --stat`, `pytest -q --tb=short`, or a cheap pre-audit subagent; main model reviews only flagged high-risk hunks.

## Hunt 4 · Workflow Loops & Output Bloat
- **Polling Anti-Pattern**: Calling task-status checks, `sleep`, or timers in a loop while holding a huge context. Every wakeup replays the full context. Replace with event-driven completion + script-side `--idle-timeout` watchdogs.
- **Duplicate File Re-Reads**: Reading the same unchanged file 3–10 times in one session.
- **High Shell Error / Retry Rate (>20%)**: Repeated quoting/syntax/path errors burning entire 100k+ turns on trivial retries.
- **Thinking-Tier Overkill**: Using `high`/`max`/`xhigh` thinking on routine file moves, git status, dispatching, or doc formatting (`thinking / visible > 3x`).

## Required Output Format When Reporting to the User
Always structure your diagnosis into:
1. **Executive Summary**: Health score, top 3 real hemorrhage sources (ranked by actual cost impact, not intuition).
2. **3-Layer Breakdown Table**: Static Injection | Runtime & Cache Physics | Workflow & Delegation Leaks.
3. **Prioritized Action Plan**:
   - **P0 (Zero-risk immediate wins)** — static cleanup, dedup, MCP profiles, subagent model downgrade.
   - **P1 (Highest-ROI workflow fixes)** — watermark discipline, cache protection, anti-polling, Tier-1 quick-fix outsourcing.
   - **P2 (Fine-tuning)** — model/thinking tier routing, periodic `--diff` audits.
4. **Estimated Savings Range** (conservative vs target %) + rollback safety note.
