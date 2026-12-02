"""Dimension I: Static Injection Tax analyzer (metrics I-1..I-6)."""
from __future__ import annotations

import collections
from typing import Any

from scripts.adapters.base import AgentSnapshot


def analyze_static_injection(snap: AgentSnapshot) -> dict[str, Any]:
    rules_always_tok = sum(r.tokens for r in snap.rules if r.always_on)
    rules_cond_tok = sum(r.tokens for r in snap.rules if not r.always_on)
    plugin_always_rules = [r for r in snap.rules if r.always_on and r.source.startswith("plugin:")]

    non_builtin_skills = [s for s in snap.skills if s.source != "builtin"]
    builtin_skills = [s for s in snap.skills if s.source == "builtin"]
    skills_total_tok = sum(s.injected_tokens for s in snap.skills)
    non_builtin_tok = sum(s.injected_tokens for s in non_builtin_skills)

    by_name: dict[str, list[str]] = collections.defaultdict(list)
    for s in snap.skills:
        by_name[s.name].append(s.source)
    duplicates = {k: v for k, v in by_name.items() if len(v) > 1}
    tombstones = [{"name": s.name, "dir": s.dir_name, "source": s.source, "tokens": s.injected_tokens} for s in snap.skills if s.is_tombstone]
    verbose_skills = sorted(
        [{"name": s.name, "source": s.source, "inj_tok": s.injected_tokens, "desc_tok": s.desc_tokens} for s in non_builtin_skills if s.desc_tokens > 80 and not s.is_tombstone],
        key=lambda x: -x["inj_tok"],
    )

    zombies = [
        {"name": s.name, "dir": s.dir_name, "source": s.source, "inj_tok": s.injected_tokens, "path": s.path}
        for s in non_builtin_skills
        if (not s.is_tombstone) and s.usage_hits == 0 and (not s.source.startswith("plugin:"))
    ]
    zombie_rate = (len(zombies) / len(non_builtin_skills) * 100.0) if (non_builtin_skills and snap.has_telemetry) else 0.0

    mcp_active = [m for m in snap.mcps if m.enabled]
    mcp_inj_tok = sum(m.injected_tokens for m in mcp_active)
    mcp_total_tools = sum(m.tool_count for m in mcp_active)
    total_sessions = len(snap.sessions)
    low_roi_mcps = []
    for m in mcp_active:
        sess_pct = (m.session_count / total_sessions * 100.0) if total_sessions > 0 else 0.0
        if (m.tool_count >= 15 or m.injected_tokens >= 100) and (not snap.has_telemetry or sess_pct < 5.0):
            low_roi_mcps.append({
                "name": m.name, "source": m.source, "tools": m.tool_count,
                "injected_tokens": m.injected_tokens, "sessions": m.session_count,
                "session_pct": round(sess_pct, 1),
            })

    # Estimated static overhead (user-controllable + builtin skills, excluding host base prompt)
    est_custom_static_tok = rules_always_tok + skills_total_tok + mcp_inj_tok

    # Compute real Turn-1 opening tax from telemetry if available
    t1_vals = [s.turns[0].fresh_input_tokens for s in snap.sessions if s.turns and s.turns[0].fresh_input_tokens > 0]
    recent_t1 = t1_vals[:40]
    median_t1 = int(sorted(t1_vals)[len(t1_vals) // 2]) if t1_vals else est_custom_static_tok
    recent_median_t1 = int(sorted(recent_t1)[len(recent_t1) // 2]) if recent_t1 else median_t1

    # Potential static savings per turn
    savable_zombies = sum(z["inj_tok"] for z in zombies)
    savable_tombstones = sum(t["tokens"] for t in tombstones)
    savable_dups = 0
    for nm, srcs in duplicates.items():
        copies = [s.injected_tokens for s in snap.skills if s.name == nm]
        if len(copies) > 1:
            savable_dups += sum(sorted(copies)[:-1])
    savable_verbose_active = sum(max(0, s.desc_tokens - 55) for s in non_builtin_skills if s.usage_hits > 0 and s.desc_tokens > 80)
    savable_mcps = sum(m["injected_tokens"] for m in low_roi_mcps)
    savable_plugin_rules = sum(r.tokens for r in plugin_always_rules)
    # Deduplicate overlap between duplicates and zombies
    est_savable_per_turn = min(
        est_custom_static_tok,
        int(savable_zombies + savable_tombstones + savable_verbose_active + savable_mcps + savable_plugin_rules + savable_dups * 0.5),
    )

    findings: list[dict[str, Any]] = []
    if recent_median_t1 >= 15000:
        findings.append({
            "id": "I-1", "severity": "HIGH", "priority": "P0",
            "title": f"Turn-1 opening tax is {recent_median_t1:,} tok (custom layer ~{est_custom_static_tok:,} tok)",
            "savable_per_turn": est_savable_per_turn,
        })
    if zombies and snap.has_telemetry:
        findings.append({
            "id": "I-2", "severity": "HIGH" if zombie_rate >= 50 else "MEDIUM", "priority": "P0",
            "title": f"{len(zombies)} zero-usage zombie skills ({zombie_rate:.1f}% of user skills, ~{savable_zombies:,} tok/turn)",
            "savable_per_turn": savable_zombies,
        })
    if duplicates or tombstones or len(verbose_skills) >= 5:
        findings.append({
            "id": "I-3", "severity": "MEDIUM", "priority": "P0",
            "title": f"{len(duplicates)} duplicate skill groups, {len(tombstones)} tombstones, {len(verbose_skills)} verbose (>80 tok) descriptions",
            "savable_per_turn": savable_dups + savable_tombstones + savable_verbose_active,
        })
    if low_roi_mcps:
        findings.append({
            "id": "I-4", "severity": "HIGH", "priority": "P0",
            "title": f"{len(low_roi_mcps)} low-ROI MCP server(s) ({sum(m['tools'] for m in low_roi_mcps)} tools, ~{savable_mcps:,} tok/turn)",
            "savable_per_turn": savable_mcps,
        })
    if plugin_always_rules:
        findings.append({
            "id": "I-5", "severity": "HIGH", "priority": "P0",
            "title": f"{len(plugin_always_rules)} plugin always-on rule(s) injecting ~{savable_plugin_rules:,} tok/turn globally",
            "savable_per_turn": savable_plugin_rules,
        })

    return {
        "turn1_median_all": median_t1,
        "turn1_median_recent": recent_median_t1,
        "custom_static_tokens": est_custom_static_tok,
        "rules_always_tokens": rules_always_tok,
        "rules_cond_tokens": rules_cond_tok,
        "rules_count": len(snap.rules),
        "plugin_always_rules": [{"source": r.source, "path": r.path, "tokens": r.tokens} for r in plugin_always_rules],
        "skills_total_count": len(snap.skills),
        "skills_user_count": len(non_builtin_skills),
        "skills_builtin_count": len(builtin_skills),
        "skills_injected_tokens": skills_total_tok,
        "skills_user_tokens": non_builtin_tok,
        "duplicate_skills": duplicates,
        "tombstone_skills": tombstones,
        "zombie_skills_count": len(zombies),
        "zombie_skills_tokens": savable_zombies,
        "zombie_rate_pct": round(zombie_rate, 1),
        "verbose_skills_count": len(verbose_skills),
        "top_verbose_skills": verbose_skills[:10],
        "mcp_active_count": len(mcp_active),
        "mcp_total_tools": mcp_total_tools,
        "mcp_injected_tokens": mcp_inj_tok,
        "low_roi_mcps": low_roi_mcps,
        "hooks_active_count": len(snap.hooks),
        "hooks": [{"name": h.name, "source": h.source, "events": h.events} for h in snap.hooks],
        "plugins": snap.plugins,
        "est_savable_per_turn": est_savable_per_turn,
        "findings": findings,
    }
