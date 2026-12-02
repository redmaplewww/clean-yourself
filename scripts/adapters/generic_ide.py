"""Generic IDE adapter: Cursor, Windsurf, OpenCode, Cline, Roo Code, GitHub Copilot, and workspace rules."""
from __future__ import annotations

from pathlib import Path

from scripts.adapters.base import AgentSnapshot, McpRecord, RuleRecord, SkillRecord
from scripts.common import est_tokens, load_json_safe, parse_frontmatter, parse_skill_md


def _add_rule_file(snap: AgentSnapshot, p: Path, source: str, check_frontmatter: bool = False) -> None:
    if not p.is_file():
        return
    snap.detected = True
    txt = p.read_text(encoding="utf-8", errors="ignore")
    always = True
    if check_frontmatter:
        meta, _ = parse_frontmatter(txt)
        if "alwaysApply" in meta:
            always = str(meta.get("alwaysApply")).lower() == "true"
        elif "applyTo" in meta or "globs" in meta:
            gl = (meta.get("applyTo") or meta.get("globs") or "").strip()
            always = gl in ("", "*", "**", "**/*")
    snap.rules.append(RuleRecord(source=source, path=str(p), tokens=est_tokens(txt), chars=len(txt), always_on=always))


def collect_generic_ide(
    home_dir: str | Path | None = None,
    workspace_dir: str | Path | None = None,
    days: int = 14,
) -> AgentSnapshot:
    home = Path(home_dir) if home_dir else Path.home()
    ws = Path(workspace_dir) if workspace_dir else Path.cwd()

    snap = AgentSnapshot(
        agent_name="generic_ide",
        detected=False,
        home_dir=str(home),
        workspace_dir=str(ws),
        has_telemetry=False,
        days_filter=days,
    )

    # 1. Directory-based rule packs (Cursor, Windsurf, Cline, Roo Code, Copilot)
    rule_globs = [
        (ws / ".cursor" / "rules", "*.mdc", "cursor:.cursor/rules", True),
        (ws / ".windsurf" / "rules", "*.md", "windsurf:.windsurf/rules", True),
        (ws / ".clinerules", "*.md", "cline:.clinerules", False),
        (ws / ".roo" / "rules", "*.md", "roo:.roo/rules", False),
        (ws / ".github" / "instructions", "*.instructions.md", "copilot:.github/instructions", True),
    ]
    for rdir, pat, src, check_fm in rule_globs:
        if rdir.is_dir():
            for fp in sorted(rdir.glob(pat)):
                _add_rule_file(snap, fp, src, check_frontmatter=check_fm)

    # 2. Single-file workspace rules
    for rel, src in [
        (".cursorrules", "cursor"),
        (".windsurfrules", "windsurf"),
        (".clinerules", "cline"),
        (".roorules", "roo"),
        (".github/copilot-instructions.md", "copilot"),
        ("AGENTS.md", "workspace"),
        ("GEMINI.md", "workspace"),
        ("CLAUDE.md", "workspace"),
    ]:
        _add_rule_file(snap, ws / rel, src, check_frontmatter=False)

    # 3. MCP configs across IDEs
    mcp_files = [
        (ws / ".cursor" / "mcp.json", "cursor:workspace"),
        (home / ".cursor" / "mcp.json", "cursor:global"),
        (home / ".codeium" / "windsurf" / "mcp_config.json", "windsurf:global"),
        (ws / ".vscode" / "mcp.json", "vscode:workspace"),
        (ws / ".roo" / "mcp.json", "roo:workspace"),
        (ws / "opencode.json", "opencode"),
    ]
    for mp, src in mcp_files:
        cfg = load_json_safe(mp, {})
        if not isinstance(cfg, dict):
            continue
        servers = cfg.get("mcpServers") or cfg.get("servers") or cfg.get("mcp")
        if isinstance(servers, dict) and servers:
            snap.detected = True
            for sname in servers:
                snap.mcps.append(McpRecord(name=sname, source=src, tool_count=0, injected_tokens=150, enabled=True))

    # 4. Workspace & Cursor skills
    for sroot, src in [
        (ws / ".agents" / "skills", "workspace_skills"),
        (ws / ".cursor" / "skills", "cursor_skills"),
    ]:
        if sroot.is_dir():
            snap.detected = True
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

    snap.notes.append("Generic IDE mode audits Cursor/Windsurf/OpenCode/Cline/Roo/Copilot static rules & MCP configs.")
    return snap
