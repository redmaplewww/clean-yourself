#!/usr/bin/env python3
"""Multi-agent MCP on-demand profiles, plugin enable/disable, and generic rule compaction."""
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

from scripts.common import atomic_write_json, atomic_write_text, est_tokens, load_json_safe, redact_secrets
from scripts.optimizers.backup import BackupManager


def _mcp_paths(home: Path, agent: str = "antigravity") -> tuple[Path, Path]:
    prof_dir = home / ".clean-yourself" / "mcp-profiles" / agent
    if agent == "claude":
        return home / ".claude" / "settings.json", prof_dir
    if agent == "cursor":
        return home / ".cursor" / "mcp.json", prof_dir
    # Default: antigravity
    return home / ".gemini" / "config" / "mcp_config.json", home / ".clean-yourself" / "mcp-profiles"


def mcp_profile_list(home_dir: str | Path | None = None, agent: str = "antigravity") -> dict[str, Any]:
    home = Path(home_dir) if home_dir else Path.home()
    mcp_cfg_path, prof_dir = _mcp_paths(home, agent=agent)
    cfg = load_json_safe(mcp_cfg_path, {})
    active = cfg.get("mcpServers") if isinstance(cfg.get("mcpServers"), dict) else {}
    archived: dict[str, Any] = {}
    if prof_dir.is_dir():
        for pf in sorted(prof_dir.glob("*.json")):
            archived[pf.stem] = load_json_safe(pf, {})
    return redact_secrets({
        "agent": agent,
        "mcp_config": str(mcp_cfg_path),
        "active_servers": list(active.keys()),
        "archived_profiles": list(archived.keys()),
        "active_details": active,
        "archived_details": archived,
    })


def mcp_profile_off(name: str, home_dir: str | Path | None = None, agent: str = "antigravity", apply: bool = True) -> dict[str, Any]:
    home = Path(home_dir) if home_dir else Path.home()
    mcp_cfg_path, prof_dir = _mcp_paths(home, agent=agent)
    cfg = load_json_safe(mcp_cfg_path, {"mcpServers": {}})
    servers = cfg.get("mcpServers") if isinstance(cfg.get("mcpServers"), dict) else {}
    if name not in servers:
        raise KeyError(f"MCP server '{name}' not found in active {mcp_cfg_path}")
    entry = servers[name]
    prof_path = prof_dir / f"{name}.json"
    backup_ts = None
    if apply:
        bm = BackupManager(home_dir=home, tag=f"mcp-off-{agent}-{name}")
        bm.backup_file(mcp_cfg_path)
        prof_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(prof_path, entry)
        bm.record_file_created(prof_path)
        del servers[name]
        cfg["mcpServers"] = servers
        atomic_write_json(mcp_cfg_path, cfg)
        backup_ts = bm.finalize()
    return redact_secrets({
        "ok": True,
        "agent": agent,
        "action": "off",
        "server": name,
        "applied": apply,
        "profile_path": str(prof_path),
        "backup_timestamp": backup_ts,
        "config_preview": entry,
    })


def mcp_profile_on(name: str, home_dir: str | Path | None = None, agent: str = "antigravity", apply: bool = True) -> dict[str, Any]:
    home = Path(home_dir) if home_dir else Path.home()
    mcp_cfg_path, prof_dir = _mcp_paths(home, agent=agent)
    prof_path = prof_dir / f"{name}.json"
    if not prof_path.is_file():
        raise FileNotFoundError(f"MCP profile not found: {prof_path}")
    entry = load_json_safe(prof_path, {})
    cfg = load_json_safe(mcp_cfg_path, {"mcpServers": {}})
    if not isinstance(cfg.get("mcpServers"), dict):
        cfg["mcpServers"] = {}
    backup_ts = None
    if apply:
        bm = BackupManager(home_dir=home, tag=f"mcp-on-{agent}-{name}")
        bm.backup_file(mcp_cfg_path)
        cfg["mcpServers"][name] = entry
        atomic_write_json(mcp_cfg_path, cfg)
        backup_ts = bm.finalize()
    return redact_secrets({
        "ok": True,
        "agent": agent,
        "action": "on",
        "server": name,
        "applied": apply,
        "backup_timestamp": backup_ts,
        "config_preview": entry,
    })


def set_plugin_enabled(name: str, enabled: bool, home_dir: str | Path | None = None, apply: bool = True) -> dict[str, Any]:
    home = Path(home_dir) if home_dir else Path.home()
    cfg_path = home / ".gemini" / "config" / "config.json"
    cfg = load_json_safe(cfg_path, {})
    if not isinstance(cfg.get("plugins"), dict):
        cfg["plugins"] = {}
    entry = cfg["plugins"].get(name)
    if not isinstance(entry, dict):
        entry = {}
    prev = entry.get("enabled", True)
    backup_ts = None
    if apply:
        bm = BackupManager(home_dir=home, tag=f"plugin-{name}")
        bm.backup_file(cfg_path)
        entry["enabled"] = bool(enabled)
        cfg["plugins"][name] = entry
        atomic_write_json(cfg_path, cfg)
        backup_ts = bm.finalize()
    return {
        "ok": True,
        "plugin": name,
        "previous_enabled": prev,
        "enabled": bool(enabled),
        "applied": apply,
        "backup_timestamp": backup_ts,
    }


def slim_rule_file(target_path: str | Path, *, home_dir: str | Path | None = None, apply: bool = False) -> dict[str, Any]:
    """Generic safe rule compactor: preserves managed HTML comment blocks, dedups blank lines, flags heavy sections."""
    p = Path(target_path).expanduser()
    if not p.is_file():
        raise FileNotFoundError(f"Rule file not found: {p}")
    old_text = p.read_text(encoding="utf-8", errors="ignore")
    old_tok = est_tokens(old_text)

    # Protect managed blocks (e.g. <!-- shadow-memory:start --> ... <!-- shadow-memory:end -->)
    protected: list[str] = []

    def _stash(m: re.Match[str]) -> str:
        protected.append(m.group(0))
        return f"__CY_PROTECTED_BLOCK_{len(protected) - 1}__"

    work = re.sub(r"<!--\s*([a-zA-Z0-9_\-]+):start\s*-->.*?<!--\s*\1:end\s*-->", _stash, old_text, flags=re.S)

    # Collapse trailing whitespace, deduplicate identical consecutive lines, and collapse >=3 blank lines
    cleaned_lines: list[str] = []
    prev_norm = None
    for ln in work.splitlines():
        s = ln.rstrip()
        if s and s == prev_norm:
            continue
        cleaned_lines.append(s)
        prev_norm = s if s else None
    new_text = re.sub(r"\n{3,}", "\n\n", "\n".join(cleaned_lines)).strip() + "\n"

    for idx, blk in enumerate(protected):
        new_text = new_text.replace(f"__CY_PROTECTED_BLOCK_{idx}__", blk)

    new_tok = est_tokens(new_text)

    # Identify heavy markdown sections (>250 tok) for AI-led semantic compression
    heavy_sections: list[dict[str, Any]] = []
    sections = re.split(r"(?m)^(?=#{1,3}\s+)", new_text)
    for sec in sections:
        st = sec.strip()
        if not st:
            continue
        tok = est_tokens(st)
        if tok > 250:
            title = st.splitlines()[0][:80]
            heavy_sections.append({"heading": title, "tokens": tok})

    backup_ts = None
    if apply and new_text != old_text:
        bm = BackupManager(home_dir=home_dir, tag="slim-rule")
        bm.backup_file(p)
        atomic_write_text(p, new_text)
        backup_ts = bm.finalize()

    return {
        "ok": True,
        "path": str(p),
        "applied": apply,
        "old_tokens": old_tok,
        "new_tokens": new_tok,
        "saved_tokens": max(0, old_tok - new_tok),
        "heavy_sections_for_ai_review": heavy_sections,
        "backup_timestamp": backup_ts,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage multi-agent MCP profiles, plugins, and rule compaction")
    parser.add_argument("--home", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_mcp = sub.add_parser("mcp-profile")
    p_mcp.add_argument("action", choices=("list", "off", "on"))
    p_mcp.add_argument("name", nargs="?", default="")
    p_mcp.add_argument("--agent", choices=("antigravity", "claude", "cursor"), default="antigravity")
    p_mcp.add_argument("--dry-run", action="store_true")

    p_pl = sub.add_parser("plugin")
    p_pl.add_argument("action", choices=("disable", "enable"))
    p_pl.add_argument("name")
    p_pl.add_argument("--dry-run", action="store_true")

    p_sr = sub.add_parser("slim-rule")
    p_sr.add_argument("--target", required=True, help="Target rule file (GEMINI.md / CLAUDE.md / AGENTS.md)")
    p_sr.add_argument("--dry-run", action="store_true")
    p_sr.add_argument("--apply", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd == "mcp-profile":
        if args.action == "list":
            print(json.dumps(mcp_profile_list(args.home, agent=args.agent), ensure_ascii=False, indent=2))
        elif args.action == "off":
            print(json.dumps(mcp_profile_off(args.name, args.home, agent=args.agent, apply=not args.dry_run), ensure_ascii=False, indent=2))
        elif args.action == "on":
            print(json.dumps(mcp_profile_on(args.name, args.home, agent=args.agent, apply=not args.dry_run), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "plugin":
        res = set_plugin_enabled(args.name, enabled=(args.action == "enable"), home_dir=args.home, apply=not args.dry_run)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "slim-rule":
        res = slim_rule_file(args.target, home_dir=args.home, apply=bool(args.apply) and not bool(args.dry_run))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
