"""Claude Code adapter: ~/.claude rules, skills, MCP, and projects/*/*.jsonl telemetry."""
from __future__ import annotations

import glob
import json
import os
import time
from datetime import datetime
from pathlib import Path

from scripts.adapters.base import (
    AgentSnapshot,
    HookRecord,
    McpRecord,
    RuleRecord,
    SessionRecord,
    SkillRecord,
    TurnRecord,
)
from scripts.common import est_tokens, load_json_safe, parse_skill_md


def _parse_ts(val: str | None) -> float | None:
    if not val:
        return None
    try:
        return datetime.fromisoformat(str(val).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def collect_claude_code(
    home_dir: str | Path | None = None,
    workspace_dir: str | Path | None = None,
    days: int = 14,
) -> AgentSnapshot:
    home = Path(home_dir) if home_dir else Path.home()
    ws = Path(workspace_dir) if workspace_dir else Path.cwd()
    claude_dir = home / ".claude"
    detected = claude_dir.is_dir()

    snap = AgentSnapshot(
        agent_name="claude_code",
        detected=detected,
        home_dir=str(home),
        workspace_dir=str(ws),
        has_telemetry=False,
        days_filter=days,
    )
    if not detected:
        return snap

    for rpath, src in [
        (claude_dir / "CLAUDE.md", "user_global"),
        (ws / "CLAUDE.md", "workspace"),
    ]:
        if rpath.is_file():
            txt = rpath.read_text(encoding="utf-8", errors="ignore")
            snap.rules.append(RuleRecord(source=src, path=str(rpath), tokens=est_tokens(txt), chars=len(txt), always_on=True))

    settings = load_json_safe(claude_dir / "settings.json", {})
    if isinstance(settings, dict):
        hooks = settings.get("hooks")
        if isinstance(hooks, dict):
            for evt, items in hooks.items():
                if isinstance(items, list):
                    snap.hooks.append(HookRecord(name=evt, source="settings.json", events=[evt], command_count=len(items)))
        mcps = settings.get("mcpServers")
        if isinstance(mcps, dict):
            for mname in mcps:
                snap.mcps.append(McpRecord(name=mname, source="settings.json", tool_count=0, injected_tokens=150, enabled=True))

    # Project .mcp.json
    pmcp = load_json_safe(ws / ".mcp.json", {})
    if isinstance(pmcp, dict) and isinstance(pmcp.get("mcpServers"), dict):
        for mname in pmcp["mcpServers"]:
            snap.mcps.append(McpRecord(name=mname, source="workspace:.mcp.json", tool_count=0, injected_tokens=150, enabled=True))

    # Skills
    for sroot, src in [(claude_dir / "skills", "claude_skills"), (home / ".agents" / "skills", "agents_global")]:
        if not sroot.is_dir():
            continue
        for d in sorted(sroot.iterdir(), key=lambda p: p.name.lower()):
            sk = d / "SKILL.md"
            if d.is_dir() and sk.is_file():
                info = parse_skill_md(sk, source=src)
                snap.skills.append(
                    SkillRecord(
                        source=src, dir_name=info["dir_name"], name=info["name"], path=info["path"],
                        description=info["description"], desc_chars=info["desc_chars"],
                        desc_tokens=info["desc_tokens"], injected_tokens=info["injected_tokens"],
                        full_tokens=info["full_tokens"], is_tombstone=info["is_tombstone"],
                    )
                )

    # Telemetry from ~/.claude/projects/*/*.jsonl
    cutoff = (time.time() - days * 86400) if days > 0 else 0.0
    for jf in glob.glob(str(claude_dir / "projects" / "*" / "*.jsonl")):
        if cutoff > 0 and os.path.getmtime(jf) < cutoff:
            continue
        srec = SessionRecord(session_id=Path(jf).stem)
        turn_idx = 0
        try:
            with open(jf, "r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if not line.strip():
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    msg = obj.get("message") if isinstance(obj.get("message"), dict) else {}
                    usage = msg.get("usage") if isinstance(msg.get("usage"), dict) else obj.get("usage")
                    if not isinstance(usage, dict):
                        continue
                    tin = int(usage.get("input_tokens") or 0) + int(usage.get("cache_creation_input_tokens") or 0)
                    tcache = int(usage.get("cache_read_input_tokens") or 0)
                    twrite = int(usage.get("cache_creation_input_tokens") or 0)
                    tout = int(usage.get("output_tokens") or 0)
                    if tin == 0 and tcache == 0 and tout == 0:
                        continue
                    turn_idx += 1
                    snap.has_telemetry = True
                    srec.turns.append(
                        TurnRecord(
                            turn_index=turn_idx,
                            timestamp=_parse_ts(obj.get("timestamp")),
                            model=str(msg.get("model") or obj.get("model") or "claude"),
                            fresh_input_tokens=tin,
                            cache_read_tokens=tcache,
                            cache_write_tokens=twrite,
                            output_tokens=tout,
                        )
                    )
        except OSError:
            continue
        if srec.turns:
            snap.sessions.append(srec)

    return snap
