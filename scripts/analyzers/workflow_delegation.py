"""Dimension III: Workflow & Outsourcing Governance analyzer (metrics III-1..III-6) + Health Score + Savings Model."""
from __future__ import annotations

import collections
from typing import Any

from scripts.adapters.base import AgentSnapshot


def analyze_workflow_delegation(
    snap: AgentSnapshot,
    static_res: dict[str, Any],
    runtime_res: dict[str, Any],
) -> dict[str, Any]:
    poll_turns = 0
    poll_fresh = 0
    poll_cache = 0
    poll_out = 0
    poll_kinds = collections.Counter()

    direct_src_edits = 0
    direct_src_edit_turns = 0
    direct_src_edit_out = 0.0
    outsourced_direct_src_edits = 0

    explore_turns = 0
    explore_fresh = 0

    dispatch_send_turns = 0
    dispatch_meta_turns = 0
    dispatch_meta_fresh = 0
    dispatch_meta_cache = 0
    high_ctx_dispatches = 0

    subagent_total = 0
    subagent_inherit = 0
    subagent_breakdown = collections.Counter()

    high_tier_fresh = 0
    total_fresh = max(1, runtime_res["total_fresh_input"])
    total_out = max(1, runtime_res["total_output"])

    for sess in snap.sessions:
        for t in sess.turns:
            ml = t.model.lower()
            if any(k in ml for k in ("high", "opus", "pro", "xhigh", "max")):
                high_tier_fresh += t.fresh_input_tokens
            if t.is_polling:
                poll_turns += 1
                poll_fresh += t.fresh_input_tokens
                poll_cache += t.cache_read_tokens
                poll_out += t.output_tokens
                poll_kinds[t.polling_kind or "poll"] += 1
            if t.direct_source_edits > 0:
                direct_src_edits += t.direct_source_edits
                direct_src_edit_turns += 1
                direct_src_edit_out += t.direct_source_edit_out_tokens
                if sess.has_outsourcing:
                    outsourced_direct_src_edits += t.direct_source_edits
            if t.is_read_only_explore:
                explore_turns += 1
                explore_fresh += t.fresh_input_tokens
            if t.is_dispatch_send:
                dispatch_send_turns += 1
                if t.context_tokens >= 80000:
                    high_ctx_dispatches += 1
            if t.is_dispatch_meta:
                dispatch_meta_turns += 1
                dispatch_meta_fresh += t.fresh_input_tokens
                dispatch_meta_cache += t.cache_read_tokens
            for stype, smodel in t.subagent_calls:
                subagent_total += 1
                subagent_breakdown[f"{stype}:{smodel}"] += 1
                if "inherit" in smodel.lower() and stype not in ("image-generator",):
                    subagent_inherit += 1

    poll_fresh_pct = (poll_fresh / total_fresh * 100.0) if runtime_res["total_fresh_input"] else 0.0
    explore_fresh_pct = (explore_fresh / total_fresh * 100.0) if runtime_res["total_fresh_input"] else 0.0
    direct_edit_out_pct = (direct_src_edit_out / total_out * 100.0) if runtime_res["total_output"] else 0.0
    high_tier_pct = (high_tier_fresh / total_fresh * 100.0) if runtime_res["total_fresh_input"] else 0.0

    findings: list[dict[str, Any]] = []
    if poll_turns >= 5:
        findings.append({
            "id": "III-1", "severity": "CRITICAL" if poll_turns >= 50 else "HIGH", "priority": "P1",
            "title": f"{poll_turns:,} polling/timer turns burned {poll_fresh:,} fresh + {poll_cache:,} cache tokens",
        })
    if direct_src_edits >= 15:
        findings.append({
            "id": "III-2", "severity": "HIGH", "priority": "P1",
            "title": f"Main model performed {direct_src_edits:,} direct source-code edits ({outsourced_direct_src_edits:,} inside outsourced sessions, ~{direct_edit_out_pct:.1f}% of output)",
        })
    if explore_fresh_pct >= 12.0:
        findings.append({
            "id": "III-3", "severity": "HIGH", "priority": "P1",
            "title": f"Main model read-only codebase exploration consumed {explore_fresh_pct:.1f}% of fresh input ({explore_turns:,} turns)",
        })
    if dispatch_meta_turns >= 10:
        findings.append({
            "id": "III-4", "severity": "MEDIUM", "priority": "P1",
            "title": f"{dispatch_meta_turns:,} pre-dispatch metadata ceremony turns ({dispatch_meta_fresh:,} fresh tok)",
        })
    if subagent_inherit >= 3:
        findings.append({
            "id": "III-5", "severity": "MEDIUM", "priority": "P0",
            "title": f"{subagent_inherit}/{subagent_total} subagent calls inherited expensive parent model instead of flash/flash_lite",
        })
    if high_ctx_dispatches >= 5:
        findings.append({
            "id": "III-6", "severity": "HIGH", "priority": "P1",
            "title": f"{high_ctx_dispatches}/{dispatch_send_turns} subordinate dispatches launched while main context >=80k (TTL bust trap)",
        })

    # Composite Health Score (0-100)
    score = 100
    # Static deductions (up to 30 pts)
    if static_res["turn1_median_recent"] > 15000:
        score -= min(12, int((static_res["turn1_median_recent"] - 15000) / 1500))
    if static_res["zombie_rate_pct"] > 40:
        score -= min(10, int((static_res["zombie_rate_pct"] - 40) / 6))
    if static_res["low_roi_mcps"]:
        score -= min(5, len(static_res["low_roi_mcps"]) * 3)
    if static_res["plugin_always_rules"]:
        score -= min(5, len(static_res["plugin_always_rules"]) * 4)

    # Runtime deductions (up to 40 pts)
    if snap.has_telemetry:
        score -= min(18, int(runtime_res["turns_200k_pct"] * 0.35))
        score -= min(16, int(runtime_res["cache_bust_pct_of_fresh"] * 0.22))
        if runtime_res["shell_nonzero_pct"] > 20:
            score -= min(6, int((runtime_res["shell_nonzero_pct"] - 20) * 0.25))
        # Workflow deductions (up to 30 pts)
        score -= min(10, int(poll_fresh_pct * 0.85) + (3 if poll_turns >= 20 else 0))
        score -= min(10, int(direct_edit_out_pct * 0.35))
        score -= min(6, int(explore_fresh_pct * 0.25))
        if subagent_inherit >= 5:
            score -= 4
    score = max(0, min(100, score))

    # Conservative & Aggressive Projected Token / Equivalent-Cost Reduction Model
    # Grounded strictly in measured waste buckets (avoiding double counting)
    w_units = runtime_res["billing_weighted_units"]
    static_turn_sav = static_res["est_savable_per_turn"]
    turns_n = runtime_res["total_turns"]
    # Static savings across turns (cache read 0.1x + fresh on Turn-1 & busts)
    est_static_units = (static_turn_sav * turns_n * 0.10) + (static_turn_sav * (len(snap.sessions) + runtime_res["cache_bust_idle_events"] + runtime_res["cache_bust_short_events"]))
    # Polling + meta ceremony removal (90% removable, almost zero overlap with static)
    est_poll_meta_units = 0.90 * ((poll_fresh + dispatch_meta_fresh) * 1.0 + (poll_cache + dispatch_meta_cache) * 0.10 + poll_out * 5.0)
    # Cache bust & 200k snowball reduction (conservative 55% of remaining bust & 200k excess)
    rem_bust_fresh = max(0, runtime_res["cache_bust_total_fresh"] - poll_fresh - dispatch_meta_fresh)
    est_cache_snowball_units = (rem_bust_fresh * 0.55) + (runtime_res["total_cache_read"] * (runtime_res["cache_200k_pct"] / 100.0) * 0.45 * 0.10)
    # Outsourcing escape + exploration + subagent downgrade
    est_delegation_units = (direct_src_edit_out * 0.60 * 5.0) + (explore_fresh * 0.50 * 0.5)

    if snap.has_telemetry and w_units > 1:
        raw_sav_pct = (est_static_units + est_poll_meta_units + est_cache_snowball_units + est_delegation_units) / w_units * 100.0
        # Cap realistically & provide conservative..target range
        low_pct = round(min(70.0, max(5.0, raw_sav_pct * 0.72)), 1)
        high_pct = round(min(82.0, max(low_pct + 5.0, raw_sav_pct * 0.96)), 1)
    else:
        st_pct = (static_turn_sav / max(1, static_res["turn1_median_recent"]) * 100.0) if static_res["turn1_median_recent"] else 0.0
        low_pct = round(min(60.0, st_pct * 0.8), 1)
        high_pct = round(min(75.0, st_pct), 1)

    return {
        "health_score": score,
        "polling_turns": poll_turns,
        "polling_fresh_tokens": poll_fresh,
        "polling_cache_tokens": poll_cache,
        "polling_fresh_pct": round(poll_fresh_pct, 1),
        "polling_kinds": dict(poll_kinds),
        "direct_source_edits": direct_src_edits,
        "direct_source_edit_turns": direct_src_edit_turns,
        "outsourced_session_direct_edits": outsourced_direct_src_edits,
        "direct_source_edit_out_tokens": int(direct_src_edit_out),
        "direct_source_edit_out_pct": round(direct_edit_out_pct, 1),
        "main_explore_turns": explore_turns,
        "main_explore_fresh_tokens": explore_fresh,
        "main_explore_fresh_pct": round(explore_fresh_pct, 1),
        "dispatch_send_turns": dispatch_send_turns,
        "dispatch_meta_turns": dispatch_meta_turns,
        "dispatch_meta_fresh_tokens": dispatch_meta_fresh,
        "dispatch_meta_cache_tokens": dispatch_meta_cache,
        "high_ctx_dispatches": high_ctx_dispatches,
        "subagent_total": subagent_total,
        "subagent_inherit_misses": subagent_inherit,
        "subagent_breakdown": dict(subagent_breakdown.most_common(12)),
        "high_tier_model_fresh_pct": round(high_tier_pct, 1),
        "projected_savings": {
            "static_per_turn_tokens": static_turn_sav,
            "static_per_turn_pct": round((static_turn_sav / max(1, static_res["turn1_median_recent"])) * 100.0, 1),
            "equivalent_cost_reduction_pct_low": low_pct,
            "equivalent_cost_reduction_pct_high": high_pct,
            "breakdown_units": {
                "static_amplified": int(est_static_units),
                "polling_and_ceremony": int(est_poll_meta_units),
                "cache_and_snowball": int(est_cache_snowball_units),
                "delegation_and_tiering": int(est_delegation_units),
            },
        },
        "findings": findings,
    }
