# `clean-yourself`

**AI-led multi-agent token consumption audit & reversible self-diet skill.**  
**跨主流 AI Coding Agent 的“AI 主动追凶 + 快速量化扫描” Token 消耗审计与可逆瘦身 Skill。**

Works across **Antigravity · Claude Code · Codex CLI · Cursor · Windsurf · OpenCode · ZCode · Cline / Roo Code · Gemini CLI / Copilot**.

---

## Why `clean-yourself`?

Most token-saving checklists only count lines in `CLAUDE.md` or `GEMINI.md`. In real multi-turn agent workflows, **static injection tax is only the entry fee** — the biggest token drains are usually:

1. **Prompt Cache TTL & Prefix Busts (40%–75% of full-price input)** — waiting >4 minutes on external jobs while holding a 200k+ context, or hooks injecting dynamic text into the system prefix.
2. **200k Long-Context Snowball** — mega-sessions crossing the 2x pricing cliff without compaction or task resets.
3. **Fake Outsourcing / Delegation Escape** — even when you delegate coding to cheaper models, heavy spec gates cause the expensive frontier model to silently edit small files directly, scout codebases with 30+ `read_file` calls, run pre-dispatch ceremonies, or leave subagents on `inherit`.
4. **Polling Loops & Output Bloat** — repeatedly checking background job status instead of waiting for completion events, re-reading unchanged files, and dumping >4KB logs into context.
5. **Static Bloat** — 0-usage zombie skills, duplicate skills across shared folders & plugins, always-on rules for niche plugins, and 100+ tool MCP servers used in <2% of sessions.

**How `clean-yourself` solves it — Hybrid Two-Engine Architecture**:
- **Primary Engine (Prompt-Led AI Detective)**: `SKILL.md` + `references/bleed-hunting-guide.md` guides the *host agent itself* to introspect its own active system prompt, inspect your actual rules/hooks/delegation workflows, and hunt non-obvious, bespoke token leaks that rigid scripts miss.
- **Secondary Engine (2-Second Zero-Dependency Fast Scanner)**: `scripts/audit.py` (Python 3.10+ stdlib only) extracts hard quantitative telemetry across installed agents, computes a 0–100 health score, renders a `<800 tok` compact summary (or standalone HTML dashboard), and tracks **Before/After `--diff`** benchmarks.

```mermaid
flowchart LR
    U["User: clean yourself / 省token"] --> P1["Phase 1: Mirror Introspection\nAI inspects own active prompt"]
    P1 --> P2["Phase 2: Fast Scan (2s)\naudit.py --agent auto / --all"]
    P2 --> P3["Phase 3: AI Bleed Hunt\nHooks, Cache TTL, Outsourcing Leaks"]
    P3 --> P4["Phase 4: P0/P1/P2 Plan\nDry-Run -> Atomic Backup -> Apply -> --diff"]
```

---

## Supported Agents & Installation

| Agent | Install Path / Method | Static Audit | Telemetry Audit |
|---|---|---:|---:|
| **Antigravity (AGY)** | `~/.agents/skills/clean-yourself` or `~/.gemini/config/skills/clean-yourself` | Yes | Exact (`transcript.jsonl`) |
| **Claude Code** | `~/.claude/skills/clean-yourself` + optional `adapters-templates/claude-command-clean-yourself.md` -> `~/.claude/commands/clean-yourself.md` | Yes | Exact (`projects/*/*.jsonl`) |
| **Codex CLI** | `~/.agents/skills/clean-yourself` (includes `agents/openai.yaml`) | Yes | Exact (`sessions/**/*.jsonl`) |
| **ZCode** | `~/.agents/skills/clean-yourself` | Yes | SQLite (`db.sqlite`) |
| **Cursor** | `.cursor/skills/clean-yourself` + optional `adapters-templates/cursor-clean-yourself.mdc` -> `.cursor/rules/` | Yes | AI-led + static |
| **Windsurf / OpenCode / Cline / Roo / Copilot** | `.agents/skills/clean-yourself` (or workspace clone) | Yes | AI-led + static |

### Quick Install

```bash
# Shared global install (works simultaneously for Antigravity, Codex CLI, ZCode, OpenCode)
git clone https://github.com/redmaplewww/clean-yourself.git ~/.agents/skills/clean-yourself

# Claude Code (also add slash command if desired)
git clone https://github.com/redmaplewww/clean-yourself.git ~/.claude/skills/clean-yourself
```

Once installed, simply ask your agent:
> `"Run clean-yourself to audit my token consumption and propose a P0/P1/P2 diet plan."`  
> 或直接说：`"用 clean-yourself 帮我做一次全链路 token 消耗体检和瘦身"`

---

## Fast Scanner & Reversible Optimizer CLI

Zero external dependencies (Python 3.10+ stdlib only):

```bash
# 1. Fast scan auto-detected agent (compact <800 tok output)
python -B scripts/audit.py --agent auto --days 14 --format compact --save-baseline baseline.json

# 2. Scan ALL installed agents on this machine at once
python -B scripts/audit.py --all --days 14 --format compact

# 3. Generate standalone zero-CDN HTML report
python -B scripts/audit.py --agent auto --days 14 --html token_audit.html

# 4. Safe optimizers (dry-run by default; --apply creates atomic backup first)
python -B scripts/optimizers/slim_skills.py --dry-run
python -B scripts/optimizers/slim_rules_mcp.py mcp-profile list --agent antigravity
python -B scripts/optimizers/slim_rules_mcp.py mcp-profile off <server_name> --agent antigravity
python -B scripts/optimizers/slim_rules_mcp.py slim-rule --target ~/.claude/CLAUDE.md --dry-run
python -B scripts/optimizers/install_guardrails.py --target ~/.claude/CLAUDE.md --lang en --dry-run

# 5. Restore archived skills or rollback any change atomically
python -B scripts/optimizers/slim_skills.py --restore <skill_name>
python -B scripts/optimizers/backup.py list
python -B scripts/optimizers/backup.py rollback <timestamp>

# 6. Verify measured savings (and check error rate guard) after 3-7 days
python -B scripts/audit.py --agent auto --days 7 --diff baseline.json --format markdown
```

---

## Privacy, Safety & Design Guarantees

- **Zero Credential Leakage**: All config/log readers run through `redact_secrets()` (automatically scrubbing `Authorization`, `api_key`, `access_token`, `secret`, `password`, `cookie`, `env`, and inline bearer/key patterns).
- **Non-Destructive by Default**: Optimizers default to `--dry-run`; `--apply` writes an atomic snapshot to `~/.clean-yourself/backups/<timestamp>/manifest.json` with one-command `rollback`. Unused skills are cold-archived to `~/.agents/skills-archive/` with an `INDEX.md`, never deleted.
- **Anti-Bloat Itself**: `SKILL.md` description is `<= 60` tokens; installed static guardrails are `<= 220` tokens with **zero dynamic text** so they never bust your prompt cache.

## Run Tests

```bash
python -B -m unittest discover -s tests -v
```

## License

[MIT](./LICENSE)
