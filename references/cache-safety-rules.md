# Prompt Cache Safety Rules

Prompt cache hits typically cost ~10% of fresh uncached input. Protecting cache prefixes yields larger savings than almost any micro-edit.

1. **Never inject dynamic text into the system prefix**: No timestamps, turn counters, git branch hashes, or changing status banners in `GEMINI.md` / `CLAUDE.md` / `AGENTS.md` or `PreInvocation` prefix hooks. Static rules only; one-shot notifications belong at the tail.
2. **Respect the 120k / 200k watermark**:
   - Compact (`/compact`) or open a fresh session before crossing `120k` tokens or when switching tasks.
   - Avoid operating at `>=200k` where providers apply 2x long-context pricing AND evict cache entries faster.
3. **Low-context dispatch before long external waits**:
   - Implicit prompt cache TTL is ~4–5 minutes.
   - Dispatching a 5–15 min external worker while holding a `250k` context guarantees a full `250k` uncached re-prefill on wakeup. Compact or start a clean `<30k` session before long dispatches.
4. **Zero polling**: Every `manage_task(status)` or timer wakeup replays the entire context window (and pays full fresh prefill if TTL expired). Rely on OS/host completion notifications + script-side `--idle-timeout`.
5. **Prevent context pollution**: Keep tool responses concise (`-q --tb=short`, `--compact-stdout`, redirect verbose logs to files and read only the tail/summary). Never re-read unchanged files.
