"""Dimension II: Runtime Context & Cache Physics analyzer (metrics II-1..II-6)."""
from __future__ import annotations

import collections
from typing import Any

from scripts.adapters.base import AgentSnapshot


def analyze_runtime_physics(snap: AgentSnapshot) -> dict[str, Any]:
    total_turns = 0
    total_fresh = 0
    total_cache = 0
    total_out = 0
    thinking_chars = 0
    visible_chars = 0

    turns_100k = 0
    fresh_100k = 0
    cache_100k = 0
    turns_200k = 0
    fresh_200k = 0
    cache_200k = 0

    fresh_turn1 = 0
    fresh_idle_bust = 0
    idle_bust_events = 0
    fresh_short_bust = 0
    short_bust_events = 0
    short_bust_causes = collections.Counter()
    fresh_normal = 0

    compactions = 0
    reread_extra = 0
    reread_sessions = 0
    big_tool_outputs = 0
    tool_output_chars = 0
    shell_total = 0
    shell_nonzero = 0
    shell_err_causes = collections.Counter()
    max_ctx_seen = 0
    by_model: dict[str, dict[str, int]] = collections.defaultdict(lambda: {"turns": 0, "fresh": 0, "cache": 0, "out": 0})

    for sess in snap.sessions:
        compactions += sess.compaction_events
        big_tool_outputs += sess.big_tool_outputs
        tool_output_chars += sess.tool_output_chars
        shell_total += sess.shell_total
        shell_nonzero += sess.shell_nonzero
        for ck, cv in sess.shell_err_causes.items():
            shell_err_causes[ck] += cv
        extra = sum(c - 1 for c in sess.file_read_counts.values() if c > 1)
        if extra > 0:
            reread_extra += extra
            reread_sessions += 1

        prev_ts: float | None = None
        prev_ctx = 0
        prev_model = ""

        for t in sess.turns:
            total_turns += 1
            total_fresh += t.fresh_input_tokens
            total_cache += t.cache_read_tokens
            total_out += t.output_tokens
            thinking_chars += t.thinking_chars
            visible_chars += t.visible_chars
            ctx = t.context_tokens
            if ctx > max_ctx_seen:
                max_ctx_seen = ctx

            bm = by_model[t.model]
            bm["turns"] += 1
            bm["fresh"] += t.fresh_input_tokens
            bm["cache"] += t.cache_read_tokens
            bm["out"] += t.output_tokens

            if ctx >= 100000:
                turns_100k += 1
                fresh_100k += t.fresh_input_tokens
                cache_100k += t.cache_read_tokens
            if ctx >= 200000:
                turns_200k += 1
                fresh_200k += t.fresh_input_tokens
                cache_200k += t.cache_read_tokens

            gap = (t.timestamp - prev_ts) if (t.timestamp is not None and prev_ts is not None) else 0.0
            if t.turn_index == 1:
                fresh_turn1 += t.fresh_input_tokens
            else:
                busted = (prev_ctx > 20000) and (
                    (t.cache_read_tokens == 0 and t.fresh_input_tokens > 15000)
                    or (prev_ctx > 30000 and t.cache_read_tokens < prev_ctx * 0.5 and t.fresh_input_tokens > 15000)
                )
                if busted:
                    if gap >= 240:
                        fresh_idle_bust += t.fresh_input_tokens
                        idle_bust_events += 1
                    else:
                        fresh_short_bust += t.fresh_input_tokens
                        short_bust_events += 1
                        if t.had_checkpoint_before or ctx < prev_ctx * 0.7:
                            short_bust_causes["compaction"] += 1
                        elif prev_model and t.model != prev_model:
                            short_bust_causes["model_switch"] += 1
                        elif t.had_system_msg_before:
                            short_bust_causes["system_msg_injected"] += 1
                        elif t.had_error_before:
                            short_bust_causes["error_retry"] += 1
                        else:
                            short_bust_causes["server_eviction_or_prefix_drift"] += 1
                else:
                    fresh_normal += t.fresh_input_tokens

            prev_ts = t.timestamp
            prev_ctx = ctx
            prev_model = t.model

    total_prompt = total_fresh + total_cache
    cache_bust_total = fresh_idle_bust + fresh_short_bust
    cache_bust_pct = (cache_bust_total / total_fresh * 100.0) if total_fresh else 0.0
    turns_200k_pct = (turns_200k / total_turns * 100.0) if total_turns else 0.0
    turns_100k_pct = (turns_100k / total_turns * 100.0) if total_turns else 0.0
    shell_err_pct = (shell_nonzero / shell_total * 100.0) if shell_total else 0.0
    think_ratio = (thinking_chars / max(1, visible_chars)) if (thinking_chars or visible_chars) else 0.0

    # Billing-weighted share (1.0x fresh, 0.1x cache, 5.0x output)
    w_fresh = total_fresh * 1.0
    w_cache = total_cache * 0.10
    w_out = total_out * 5.0
    w_sum = max(1.0, w_fresh + w_cache + w_out)

    findings: list[dict[str, Any]] = []
    if turns_200k_pct >= 15.0:
        findings.append({
            "id": "II-1", "severity": "CRITICAL" if turns_200k_pct >= 35 else "HIGH", "priority": "P1",
            "title": f"{turns_200k_pct:.1f}% of turns run at >=200k ctx (2x tier cliff; max {max_ctx_seen:,})",
        })
    if cache_bust_pct >= 25.0:
        findings.append({
            "id": "II-2", "severity": "CRITICAL" if cache_bust_pct >= 50 else "HIGH", "priority": "P1",
            "title": f"{cache_bust_pct:.1f}% of fresh input ({cache_bust_total:,}) burned on cache busts ({idle_bust_events} idle TTL, {short_bust_events} short-gap)",
        })
    if total_turns > 100 and compactions < max(1, total_turns // 120):
        findings.append({
            "id": "II-3", "severity": "MEDIUM", "priority": "P1",
            "title": f"Only {compactions} compactions across {total_turns:,} turns",
        })
    if reread_extra >= 20:
        findings.append({
            "id": "II-4", "severity": "MEDIUM", "priority": "P1",
            "title": f"{reread_extra:,} duplicate file re-reads across {reread_sessions} sessions",
        })
    if shell_err_pct >= 20.0 or big_tool_outputs >= 50:
        findings.append({
            "id": "II-5", "severity": "MEDIUM", "priority": "P1",
            "title": f"Shell non-zero rate {shell_err_pct:.1f}% ({shell_nonzero}/{shell_total}); {big_tool_outputs:,} tool outputs >4KB",
        })
    if think_ratio >= 2.5:
        findings.append({
            "id": "II-6", "severity": "MEDIUM", "priority": "P2",
            "title": f"Thinking/visible char ratio is {think_ratio:.2f}x (over-thinking on routine turns)",
        })

    return {
        "sessions_count": len(snap.sessions),
        "total_turns": total_turns,
        "total_prompt_tokens": total_prompt,
        "total_fresh_input": total_fresh,
        "total_cache_read": total_cache,
        "total_output": total_out,
        "cache_hit_pct": round((total_cache / total_prompt * 100.0) if total_prompt else 0.0, 1),
        "billing_weighted_units": round(w_sum, 1),
        "billing_share_pct": {
            "fresh_input": round(w_fresh / w_sum * 100.0, 1),
            "cache_read": round(w_cache / w_sum * 100.0, 1),
            "output": round(w_out / w_sum * 100.0, 1),
        },
        "max_context_seen": max_ctx_seen,
        "turns_100k_pct": round(turns_100k_pct, 1),
        "turns_200k_pct": round(turns_200k_pct, 1),
        "fresh_200k_pct": round((fresh_200k / total_fresh * 100.0) if total_fresh else 0.0, 1),
        "cache_200k_pct": round((cache_200k / total_cache * 100.0) if total_cache else 0.0, 1),
        "cache_bust_total_fresh": cache_bust_total,
        "cache_bust_pct_of_fresh": round(cache_bust_pct, 1),
        "cache_bust_idle_fresh": fresh_idle_bust,
        "cache_bust_idle_events": idle_bust_events,
        "cache_bust_short_fresh": fresh_short_bust,
        "cache_bust_short_events": short_bust_events,
        "cache_bust_short_causes": dict(short_bust_causes),
        "fresh_turn1": fresh_turn1,
        "fresh_normal_delta": fresh_normal,
        "compactions": compactions,
        "duplicate_file_rereads": reread_extra,
        "reread_sessions": reread_sessions,
        "big_tool_outputs_4kb": big_tool_outputs,
        "tool_output_chars": tool_output_chars,
        "shell_total": shell_total,
        "shell_nonzero": shell_nonzero,
        "shell_nonzero_pct": round(shell_err_pct, 1),
        "shell_err_causes": dict(shell_err_causes),
        "thinking_visible_ratio": round(think_ratio, 2),
        "by_model": dict(sorted(by_model.items(), key=lambda x: -x[1]["fresh"])[:10]),
        "findings": findings,
    }
