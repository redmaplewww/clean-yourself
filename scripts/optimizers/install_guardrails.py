#!/usr/bin/env python3
"""Idempotent static token-efficiency guardrail installer (<=220 tokens, zero dynamic text)."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.common import atomic_write_text, est_tokens
from scripts.optimizers.backup import BackupManager

START_MARK = "<!-- clean-yourself:start -->"
END_MARK = "<!-- clean-yourself:end -->"

GUARDRAIL_BLOCK_EN = f"""{START_MARK}
## Token Efficiency & Cache-Safety Guardrails
1. **Watermark & Cache TTL**: Suggest `/compact` or a fresh session near 120k or on task switches; avoid >=200k. Dispatch long (>3m) external jobs at low context.
2. **Zero Polling**: After launching background tasks/subagents, never poll status or set timers; await completion events.
3. **Delegation & Tiering**: Route scouting and routine subagents to fast/cheap tiers (`flash`/`haiku`/`mini`, never `inherit`). Outsource >20-line/multi-file edits (quick-fix lane for small edits).
4. **No Re-Reads & Compact Output**: Never re-read unchanged files. Use `-q --tb=short` / `--stat`; redirect huge logs to files.
{END_MARK}"""

GUARDRAIL_BLOCK_ZH = f"""{START_MARK}
## Token 效率与防漏损铁律
1. **水位与防 Cache 击穿**：近 120k 或跨任务即建议 `/compact` 或新会话，禁在 ≥200k 长跑；长耗时外包优先低水位派发。
2. **绝对禁轮询**：派发后台任务/子代理/外包后严禁轮询状态或设循环定时，静待系统事件唤醒。
3. **外包与子代理降级**：探库与常规子代理优先降级到快/低价模型（如 `flash`/`haiku`/`mini`，禁默认 `inherit`）；源码改动 >20 行或跨文件一律外包（小改动走快速通道，大需求走完整规范）。
4. **防重读与瘦输出**：未变文件勿重读；测试/diff 加紧凑参数（`-q --tb=short`、`--stat`），大日志落盘只读摘要。
{END_MARK}"""

# Default alias preserved for backwards compatibility
GUARDRAIL_BLOCK = GUARDRAIL_BLOCK_ZH


def get_guardrail_block(lang: str = "en") -> str:
    return GUARDRAIL_BLOCK_ZH if lang.lower().startswith("zh") else GUARDRAIL_BLOCK_EN


def apply_guardrails(
    target_path: str | Path,
    *,
    home_dir: str | Path | None = None,
    lang: str = "en",
    apply: bool = False,
    remove: bool = False,
) -> dict[str, Any]:
    p = Path(target_path).expanduser()
    old_text = p.read_text(encoding="utf-8", errors="ignore") if p.is_file() else ""
    pattern = re.compile(re.escape(START_MARK) + r".*?" + re.escape(END_MARK), re.S)
    block = get_guardrail_block(lang)

    if remove:
        new_text = re.sub(r"\n{3,}", "\n\n", pattern.sub("", old_text)).strip()
        new_text = (new_text + "\n") if new_text else ""
        action = "remove"
    else:
        if pattern.search(old_text):
            new_text = pattern.sub(block, old_text)
            action = "update"
        else:
            sep = "\n\n" if old_text.strip() else ""
            new_text = old_text.rstrip() + sep + block + "\n"
            action = "insert"

    changed = new_text != old_text
    backup_ts = None
    if apply and changed:
        bm = BackupManager(home_dir=home_dir, tag="guardrails")
        bm.backup_file(p)
        atomic_write_text(p, new_text)
        backup_ts = bm.finalize()

    return {
        "ok": True,
        "target": str(p),
        "lang": lang,
        "action": action,
        "changed": changed,
        "applied": apply,
        "guardrail_tokens": est_tokens(block),
        "backup_timestamp": backup_ts,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install/remove static clean-yourself guardrail block")
    parser.add_argument("--target", required=True, help="Target rule file (GEMINI.md / CLAUDE.md / AGENTS.md)")
    parser.add_argument("--home", default=None)
    parser.add_argument("--lang", choices=("en", "zh"), default="en")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--remove", action="store_true")
    args = parser.parse_args(argv)

    res = apply_guardrails(
        args.target,
        home_dir=args.home,
        lang=args.lang,
        apply=bool(args.apply) and not bool(args.dry_run),
        remove=bool(args.remove),
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
