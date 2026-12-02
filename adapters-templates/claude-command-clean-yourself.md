---
description: Run a full 3D AI-led token consumption audit and reversible optimization plan for Claude Code and other installed agents.
---

Follow the `clean-yourself` protocol:
1. **Mirror Self-Check**: Inspect your own active `CLAUDE.md`, skills, hooks, and MCP tool definitions right now.
2. **Fast Local Scan**: Run `python -B ~/.agents/skills/clean-yourself/scripts/audit.py --agent claude --days 14 --format compact` (or `--all` to include Antigravity/Codex/Cursor/ZCode).
3. **AI Deep Bleed Hunt**: Check `~/.claude/CLAUDE.md`, project `CLAUDE.md`, `~/.claude/settings.json`, `.mcp.json`, and recent session patterns for:
   - Static opening tax, zombie skills, cross-agent duplicates, low-ROI MCPs
   - `cache_creation_input_tokens` spikes, >120k/>200k context snowball, dynamic hook prefix drift
   - Subagents not downgraded to `haiku`/`sonnet`, blind file reading, polling loops, verbose test dumps
4. **Prescribe & Confirm**: Output a prioritized P0/P1/P2 plan with estimated savings and wait for user approval before modifying any file. Never expose secrets.
