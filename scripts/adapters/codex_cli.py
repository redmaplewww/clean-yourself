"""Codex CLI adapter: ~/.codex AGENTS.md, config.toml, sessions JSONL."""
from __future__ import annotations

import glob
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from scripts.adapters.base import (
    AgentSnapshot,
    McpRecord,
    RuleRecord,
    SessionRecord,
    SkillRecord,
    TurnRecord,
)
from scripts.common import est_tokens, parse_skill_md


def _parse_ts(val: str | None) -> float | None:
    if not val:
        return None
    try:
        return datetime.fromisoformat(str(val).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def collect_codex_cli(
    home_dir: str | Path | None = None,
    workspace_dir: str | Path | None = None,
    days: int = 14,
) -> AgentSnapshot:
    home = Path(home_dir) if home_dir else Path.home()
    ws = Path(workspace_dir) if workspace_dir else Path.cwd()
    codex_dir = home / ".codex"
    detected = codex_dir.is_dir()

    snap = AgentSnapshot(
        agent_name="codex_cli",
        detected=detected,
        home_dir=str(home),
        workspace_dir=str(ws),
        has_telemetry=False,
        days_filter=days,
    )
    if not detected:
        return snap

    for rpath, src in [(codex_dir / "AGENTS.md", "user_global"), (ws / "AGENTS.md", "workspace")]:
        if rpath.is_file():
            txt = rpath.read_text(encoding="utf-8", errors="ignore")
            snap.rules.append(RuleRecord(source=src, path=str(rpath), tokens=est_tokens(txt), chars=len(txt), always_on=True))

    cfg_toml = codex_dir / "config.toml"
    if cfg_toml.is_file():
        txt = cfg_toml.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"^\s*\[mcp_servers\.([A-Za-z0-9_\-]+)\]", txt, re.M):
            snap.mcps.append(McpRecord(name=m.group(1), source="config.toml", tool_count=0, injected_tokens=120, enabled=True))

    sroot = home / ".agents" / "skills"
    if sroot.is_dir():
        for d in sorted(sroot.iterdir(), key=lambda p: p.name.lower()):
            sk = d / "SKILL.md"
            if d.is_dir() and sk.is_file():
                info = parse_skill_md(sk, source="agents_global")
                snap.skills.append(
                    SkillRecord(
                        source="agents_global", dir_name=info["dir_name"], name=info["name"], path=info["path"],
                        description=info["description"], desc_chars=info["desc_chars"],
                        desc_tokens=info["desc_tokens"], injected_tokens=info["injected_tokens"],
                        full_tokens=info["full_tokens"], is_tombstone=info["is_tombstone"],
                    )
                )

    cutoff = (time.time() - days * 86400) if days > 0 else 0.0
    for jf in glob.glob(str(codex_dir / "sessions" / "**" / "*.jsonl"), recursive=True):
        if cutoff > 0 and os.path.getmtime(jf) < cutoff:
            continue
        srec = SessionRecord(session_id=Path(jf).stem)
        turn_idx = 0
        cur_model = "codex"
        try:
            with open(jf, "r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if not line.strip():
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else obj
                    if isinstance(payload, dict) and payload.get("model"):
                        cur_model = str(payload["model"])
                    usage = None
                    if isinstance(payload, dict):
                        info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
                        usage = info.get("last_token_usage") or payload.get("usage")
                    if not isinstance(usage, dict):
                        continue
                    tin_total = int(usage.get("input_tokens") or 0)
                    tcache = int(usage.get("cached_input_tokens") or usage.get("cache_read_tokens") or 0)
                    tfresh = max(0, tin_total - tcache)
                    tout = int(usage.get("output_tokens") or 0)
                    if tin_total == 0 and tout == 0:
                        continue
                    turn_idx += 1
                    snap.has_telemetry = True
                    srec.turns.append(
                        TurnRecord(
                            turn_index=turn_idx,
                            timestamp=_parse_ts(obj.get("timestamp")),
                            model=cur_model,
                            fresh_input_tokens=tfresh,
                            cache_read_tokens=tcache,
                            cache_write_tokens=0,
                            output_tokens=tout,
                        )
                    )
        except OSError:
            continue
        if srec.turns:
            snap.sessions.append(srec)

    return snap
