"""Antigravity adapter: static injection + transcript.jsonl telemetry."""
from __future__ import annotations

import collections
import glob
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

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

SOURCE_CODE_EXTS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".mjs", ".cjs",
    ".go", ".rs", ".java", ".cpp", ".c", ".h", ".vue", ".svelte", ".sh", ".ps1", ".sql",
}


def _parse_iso_ts(val: str | None) -> float | None:
    if not val:
        return None
    try:
        return datetime.fromisoformat(str(val).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def _is_source_code_path(fp: str) -> bool:
    low = fp.lower().replace("\\", "/")
    if "/brain/" in low and "/scratch/" in low:
        return False
    if any(x in low for x in ("dev-spec", "test-spec", "dev_spec", "test_spec")):
        return False
    return os.path.splitext(low)[1] in SOURCE_CODE_EXTS


def _scan_skills_in_root(root: Path, source: str) -> list[SkillRecord]:
    out: list[SkillRecord] = []
    if not root.is_dir():
        return out
    for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir():
            continue
        sk = entry / "SKILL.md"
        if not sk.is_file():
            continue
        info = parse_skill_md(sk, source=source)
        out.append(
            SkillRecord(
                source=source,
                dir_name=info["dir_name"],
                name=info["name"],
                path=info["path"],
                description=info["description"],
                desc_chars=info["desc_chars"],
                desc_tokens=info["desc_tokens"],
                injected_tokens=info["injected_tokens"],
                full_tokens=info["full_tokens"],
                is_tombstone=info["is_tombstone"],
            )
        )
    return out


def _is_plugin_enabled(name: str, plugin_dir: Path, cfg_plugins: dict[str, Any]) -> bool:
    if name in cfg_plugins and isinstance(cfg_plugins[name], dict) and "enabled" in cfg_plugins[name]:
        return bool(cfg_plugins[name]["enabled"])
    pmeta = load_json_safe(plugin_dir / "plugin.json", {})
    if isinstance(pmeta, dict) and pmeta.get("disabled") is True:
        return False
    return True


def collect_antigravity(
    home_dir: str | Path | None = None,
    workspace_dir: str | Path | None = None,
    days: int = 14,
) -> AgentSnapshot:
    home = Path(home_dir) if home_dir else Path.home()
    ws = Path(workspace_dir) if workspace_dir else Path.cwd()
    gemini_dir = home / ".gemini"
    config_dir = gemini_dir / "config"
    agy_dir = gemini_dir / "antigravity"
    agents_dir = home / ".agents"

    detected = gemini_dir.is_dir() or agy_dir.is_dir()
    snap = AgentSnapshot(
        agent_name="antigravity",
        detected=detected,
        home_dir=str(home),
        workspace_dir=str(ws),
        has_telemetry=False,
        days_filter=days,
    )
    if not detected:
        return snap

    cfg = load_json_safe(config_dir / "config.json", {})
    cfg_plugins = cfg.get("plugins") if isinstance(cfg.get("plugins"), dict) else {}

    # 1. Global Rules
    for rpath, src in [
        (gemini_dir / "GEMINI.md", "user_global"),
        (gemini_dir / "AGENTS.md", "user_global"),
        (ws / "AGENTS.md", "workspace"),
        (ws / "GEMINI.md", "workspace"),
    ]:
        if rpath.is_file():
            txt = rpath.read_text(encoding="utf-8", errors="ignore")
            snap.rules.append(
                RuleRecord(source=src, path=str(rpath), tokens=est_tokens(txt), chars=len(txt), always_on=True)
            )

    # 2. Global Hooks
    hooks_cfg = load_json_safe(config_dir / "hooks.json", {})
    if isinstance(hooks_cfg, dict):
        for hname, hdef in hooks_cfg.items():
            if not isinstance(hdef, dict) or hdef.get("enabled") is False:
                continue
            evts = [k for k, v in hdef.items() if k != "enabled" and isinstance(v, list)]
            cnt = sum(len(hdef[e]) for e in evts)
            snap.hooks.append(HookRecord(name=hname, source="global", events=evts, command_count=cnt))

    # 3. Plugins (respect config.json enabled flag)
    enabled_plugin_mcps: dict[str, str] = {}
    pdir = config_dir / "plugins"
    if pdir.is_dir():
        for entry in sorted(pdir.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_dir():
                continue
            pname = entry.name
            enabled = _is_plugin_enabled(pname, entry, cfg_plugins)
            snap.plugins[pname] = {"enabled": enabled, "path": str(entry)}
            if not enabled:
                continue
            # Plugin rules
            rdir = entry / "rules"
            if rdir.is_dir():
                for rfile in sorted(rdir.glob("*.md")):
                    txt = rfile.read_text(encoding="utf-8", errors="ignore")
                    snap.rules.append(
                        RuleRecord(
                            source=f"plugin:{pname}",
                            path=str(rfile),
                            tokens=est_tokens(txt),
                            chars=len(txt),
                            always_on=True,
                            notes="Plugin AGENTS.md ignores frontmatter and loads on every turn while plugin is enabled.",
                        )
                    )
            # Plugin skills
            snap.skills.extend(_scan_skills_in_root(entry / "skills", f"plugin:{pname}"))
            # Plugin hooks
            phooks = load_json_safe(entry / "hooks.json", {})
            if isinstance(phooks, dict):
                for hname, hdef in phooks.items():
                    if not isinstance(hdef, dict) or hdef.get("enabled") is False:
                        continue
                    evts = [k for k, v in hdef.items() if k != "enabled" and isinstance(v, list)]
                    cnt = sum(len(hdef[e]) for e in evts)
                    snap.hooks.append(HookRecord(name=hname, source=f"plugin:{pname}", events=evts, command_count=cnt))
            # Plugin MCPs
            pmcp = load_json_safe(entry / "mcp_config.json", {})
            if isinstance(pmcp, dict) and isinstance(pmcp.get("mcpServers"), dict):
                for sname in pmcp["mcpServers"]:
                    # Antigravity namespaces plugin mcp servers as <plugin>_<server>
                    enabled_plugin_mcps[f"{pname}_{sname}"] = f"plugin:{pname}"
                    enabled_plugin_mcps[sname] = f"plugin:{pname}"

    # 4. Skills (global + gemini_config + builtin)
    snap.skills.extend(_scan_skills_in_root(agents_dir / "skills", "agents_global"))
    snap.skills.extend(_scan_skills_in_root(config_dir / "skills", "gemini_config"))
    snap.skills.extend(_scan_skills_in_root(agy_dir / "builtin" / "skills", "builtin"))

    # 5. Active MCP servers (global mcp_config.json + enabled plugins)
    global_mcp_cfg = load_json_safe(config_dir / "mcp_config.json", {})
    active_mcp_sources: dict[str, str] = {}
    if isinstance(global_mcp_cfg, dict) and isinstance(global_mcp_cfg.get("mcpServers"), dict):
        for sname in global_mcp_cfg["mcpServers"]:
            active_mcp_sources[sname] = "global"
    for sname, src in enabled_plugin_mcps.items():
        if sname not in active_mcp_sources:
            active_mcp_sources[sname] = src

    mcp_disk_root = agy_dir / "mcp"
    seen_mcp: set[str] = set()
    if mcp_disk_root.is_dir():
        for sdir in sorted(mcp_disk_root.iterdir(), key=lambda p: p.name.lower()):
            if not sdir.is_dir():
                continue
            sname = sdir.name
            if sname not in active_mcp_sources:
                # Disabled plugin or removed from mcp_config.json -> do NOT count as active!
                continue
            seen_mcp.add(sname)
            jsons = [f for f in sdir.iterdir() if f.suffix == ".json" and f.is_file()]
            schema_bytes = sum(f.stat().st_size for f in jsons)
            tool_names = [f.stem for f in jsons]
            # Lazy tools list names in prompt (~1 line per tool)
            inj_tok = est_tokens("\n".join(tool_names)) if tool_names else 10
            snap.mcps.append(
                McpRecord(
                    name=sname,
                    source=active_mcp_sources[sname],
                    tool_count=len(jsons),
                    injected_tokens=inj_tok,
                    schema_bytes=schema_bytes,
                    enabled=True,
                )
            )
    # Also include configured global MCPs that have no cached schema dir yet
    for sname, src in active_mcp_sources.items():
        if src == "global" and sname not in seen_mcp:
            snap.mcps.append(McpRecord(name=sname, source=src, tool_count=0, injected_tokens=15, enabled=True))

    # 6. Transcripts telemetry
    brain_dir = agy_dir / "brain"
    tr_paths = sorted(
        glob.glob(str(brain_dir / "*" / ".system_generated" / "logs" / "transcript.jsonl")),
        key=lambda p: os.path.getmtime(p),
        reverse=True,
    )
    cutoff_ts = (time.time() - days * 86400) if days > 0 else 0.0
    skill_hits = collections.Counter()
    mcp_call_cnt = collections.Counter()
    mcp_sess_sets: dict[str, set[str]] = collections.defaultdict(set)

    for tp in tr_paths:
        if cutoff_ts > 0 and os.path.getmtime(tp) < cutoff_ts:
            continue
        conv_id = Path(tp).parents[2].name
        srec = SessionRecord(session_id=conv_id)
        turn_idx = 0
        had_chk = False
        had_sys = False
        had_err = False

        try:
            with open(tp, "r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if not line.strip():
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    typ = str(obj.get("type") or "")
                    if typ != "PLANNER_RESPONSE":
                        if typ == "CHECKPOINT":
                            had_chk = True
                            srec.compaction_events += 1
                        elif typ == "SYSTEM_MESSAGE":
                            had_sys = True
                        elif typ == "ERROR_MESSAGE":
                            had_err = True
                        content = obj.get("content", "")
                        clen = len(content) if isinstance(content, str) else len(json.dumps(content, ensure_ascii=False))
                        srec.tool_output_chars += clen
                        if clen > 4000:
                            srec.big_tool_outputs += 1
                        if isinstance(content, str) and "Command exited with code " in content:
                            srec.shell_total += 1
                            if "Command exited with code 0" not in content[:200]:
                                srec.shell_nonzero += 1
                                if "ParserError" in content or "Unexpected token" in content:
                                    srec.shell_err_causes["powershell_syntax"] = srec.shell_err_causes.get("powershell_syntax", 0) + 1
                                elif "Traceback" in content or "Error:" in content:
                                    srec.shell_err_causes["runtime_exception"] = srec.shell_err_causes.get("runtime_exception", 0) + 1
                                elif "FAILED" in content or "AssertionError" in content:
                                    srec.shell_err_causes["test_failure"] = srec.shell_err_causes.get("test_failure", 0) + 1
                                else:
                                    srec.shell_err_causes["other_nonzero"] = srec.shell_err_causes.get("other_nonzero", 0) + 1
                        continue

                    if "input_tokens" not in obj and "output_tokens" not in obj:
                        continue
                    tin = int(obj.get("input_tokens") or 0)
                    tcache = int(obj.get("cache_read_tokens") or 0)
                    tout = int(obj.get("output_tokens") or 0)
                    turn_idx += 1
                    snap.has_telemetry = True

                    tcalls = obj.get("tool_calls") or []
                    tnames: list[str] = []
                    is_poll = False
                    poll_kind = ""
                    is_disp_send = False
                    is_disp_meta = False
                    direct_edits = 0
                    sub_calls: list[tuple[str, str]] = []

                    for tc in tcalls:
                        if not isinstance(tc, dict):
                            continue
                        tn = str(tc.get("name") or "")
                        tnames.append(tn)
                        args = tc.get("arguments") or tc.get("args") or {}
                        if isinstance(args, str):
                            try:
                                args = json.loads(args)
                            except Exception:
                                args = {"raw": args}

                        if tn == "read_file":
                            fp = str(args.get("Path") or "").strip('"')
                            if fp:
                                key_fp = fp.lower()
                                srec.file_read_counts[key_fp] = srec.file_read_counts.get(key_fp, 0) + 1
                                m = re.search(r"skills[\\/]([^\\/]+)[\\/]skill\.md", fp, re.I)
                                if m:
                                    skn = m.group(1)
                                    srec.used_skills.add(skn)
                                    skill_hits[skn] += 1
                        elif tn in ("write_file", "edit_file"):
                            fp = str(args.get("Path") or "").strip('"')
                            if fp and _is_source_code_path(fp):
                                direct_edits += 1
                                ext = os.path.splitext(fp.lower())[1]
                                srec.source_edit_exts[ext] = srec.source_edit_exts.get(ext, 0) + 1
                        elif tn == "manage_task":
                            act = str(args.get("Action") or "").strip('"')
                            if act in ("status", "list", ""):
                                is_poll = True
                                poll_kind = f"manage_task:{act or 'unknown'}"
                        elif tn == "schedule":
                            is_poll = True
                            poll_kind = "schedule"
                        elif tn == "invoke_subagent":
                            st = str(args.get("TypeName") or "unknown").strip('"')
                            sm = str(args.get("Model") or "inherit(default)").strip('"')
                            sub_calls.append((st, sm))
                        elif tn == "call_mcp_tool":
                            srv = str(args.get("ServerName") or "").strip('"')
                            if srv:
                                srec.used_mcps[srv] = srec.used_mcps.get(srv, 0) + 1
                                mcp_call_cnt[srv] += 1
                                mcp_sess_sets[srv].add(conv_id)
                        elif tn == "run_command":
                            cmd = str(args.get("CommandLine") or "")
                            # Detect any invoked skill script automatically (skills/<name>/scripts/...)
                            for sm in re.finditer(r"skills[\\/]([^\\/\s\"']+)[\\/]scripts[\\/]", cmd, re.I):
                                skill_hits[sm.group(1)] += 1
                            if "_dispatch.py" in cmd or "codex exec" in cmd:
                                srec.has_outsourcing = True
                                if " send " in cmd or "codex exec" in cmd:
                                    is_disp_send = True
                                else:
                                    is_disp_meta = True

                    is_ro_explore = bool(tnames) and all(t in ("read_file", "update_focus", "update_steps", "search_web") for t in tnames) and ("read_file" in tnames)
                    edit_out = (tout * (direct_edits / max(1, len(tcalls)))) if direct_edits else 0.0

                    srec.turns.append(
                        TurnRecord(
                            turn_index=turn_idx,
                            timestamp=_parse_iso_ts(obj.get("created_at")),
                            model=str(obj.get("model") or "unknown"),
                            fresh_input_tokens=tin,
                            cache_read_tokens=tcache,
                            cache_write_tokens=0,
                            output_tokens=tout,
                            thinking_chars=len(obj.get("thinking") or "") if isinstance(obj.get("thinking"), str) else 0,
                            visible_chars=len(obj.get("content") or "") if isinstance(obj.get("content"), str) else 0,
                            tool_names=tnames,
                            had_checkpoint_before=had_chk,
                            had_system_msg_before=had_sys,
                            had_error_before=had_err,
                            is_polling=is_poll,
                            polling_kind=poll_kind,
                            is_dispatch_send=is_disp_send,
                            is_dispatch_meta=is_disp_meta,
                            is_read_only_explore=is_ro_explore,
                            direct_source_edits=direct_edits,
                            direct_source_edit_out_tokens=edit_out,
                            subagent_calls=sub_calls,
                        )
                    )
                    had_chk = False
                    had_sys = False
                    had_err = False
        except OSError:
            continue

        if srec.turns:
            snap.sessions.append(srec)

    # Attach usage hits to skills & mcps
    for sk in snap.skills:
        sk.usage_hits = skill_hits.get(sk.name, 0) + (skill_hits.get(sk.dir_name, 0) if sk.dir_name != sk.name else 0)
    for mc in snap.mcps:
        mc.call_count = mcp_call_cnt.get(mc.name, 0)
        mc.session_count = len(mcp_sess_sets.get(mc.name, set()))

    return snap
