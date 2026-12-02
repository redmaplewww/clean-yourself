"""ZCode adapter: ~/.zcode AGENTS.md, shared skills, read-only db.sqlite."""
from __future__ import annotations

import glob
import sqlite3
from pathlib import Path

from scripts.adapters.base import AgentSnapshot, RuleRecord, SessionRecord, SkillRecord, TurnRecord
from scripts.common import est_tokens, parse_skill_md


def collect_zcode(
    home_dir: str | Path | None = None,
    workspace_dir: str | Path | None = None,
    days: int = 14,
) -> AgentSnapshot:
    home = Path(home_dir) if home_dir else Path.home()
    ws = Path(workspace_dir) if workspace_dir else Path.cwd()
    zdir = home / ".zcode"
    detected = zdir.is_dir()

    snap = AgentSnapshot(
        agent_name="zcode",
        detected=detected,
        home_dir=str(home),
        workspace_dir=str(ws),
        has_telemetry=False,
        days_filter=days,
    )
    if not detected:
        return snap

    for rpath, src in [(zdir / "AGENTS.md", "user_global"), (ws / "AGENTS.md", "workspace")]:
        if rpath.is_file():
            txt = rpath.read_text(encoding="utf-8", errors="ignore")
            snap.rules.append(RuleRecord(source=src, path=str(rpath), tokens=est_tokens(txt), chars=len(txt), always_on=True))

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

    # Read-only probe of db.sqlite (schema tolerant across ZCode versions)
    dbs = glob.glob(str(zdir / "**" / "db.sqlite"), recursive=True)
    if dbs:
        db_path = Path(dbs[0])
        try:
            conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
            cur = conn.cursor()
            tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "sessions" in tables:
                snap.notes.append(f"ZCode SQLite detected: {db_path.name}")
            if "messages" in tables:
                cols = {r[1] for r in cur.execute("PRAGMA table_info(messages)")}
                if {"session_id", "input_tokens", "output_tokens"}.issubset(cols):
                    rows = cur.execute(
                        "SELECT session_id, COALESCE(model,'zcode'), COALESCE(input_tokens,0), COALESCE(output_tokens,0) FROM messages LIMIT 5000"
                    ).fetchall()
                    by_sid: dict[str, SessionRecord] = {}
                    for sid, mdl, tin, tout in rows:
                        if tin == 0 and tout == 0:
                            continue
                        sr = by_sid.setdefault(str(sid), SessionRecord(session_id=str(sid)))
                        sr.turns.append(
                            TurnRecord(
                                turn_index=len(sr.turns) + 1,
                                timestamp=None,
                                model=str(mdl),
                                fresh_input_tokens=int(tin),
                                cache_read_tokens=0,
                                cache_write_tokens=0,
                                output_tokens=int(tout),
                            )
                        )
                        snap.has_telemetry = True
                    snap.sessions.extend(by_sid.values())
            conn.close()
        except Exception:
            snap.notes.append("ZCode SQLite present but schema unavailable for direct token telemetry.")

    return snap
