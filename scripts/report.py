"""Compact CLI, Markdown, Diff, and standalone HTML report generators."""
from __future__ import annotations

import html
from typing import Any


def compute_diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    bs, as_ = before["static"], after["static"]
    br, ar = before["runtime"], after["runtime"]
    bw, aw = before["workflow"], after["workflow"]

    def _d(a: float, b: float) -> dict[str, Any]:
        delta = b - a
        pct = (delta / a * 100.0) if a else 0.0
        return {"before": a, "after": b, "delta": round(delta, 2), "pct": round(pct, 1)}

    return {
        "agent": after["agent"],
        "health_score": _d(bw["health_score"], aw["health_score"]),
        "custom_static_tokens_per_turn": _d(bs["custom_static_tokens"], as_["custom_static_tokens"]),
        "skills_user_count": _d(bs["skills_user_count"], as_["skills_user_count"]),
        "skills_injected_tokens": _d(bs["skills_injected_tokens"], as_["skills_injected_tokens"]),
        "rules_always_tokens": _d(bs["rules_always_tokens"], as_["rules_always_tokens"]),
        "mcp_active_count": _d(bs["mcp_active_count"], as_["mcp_active_count"]),
        "mcp_total_tools": _d(bs["mcp_total_tools"], as_["mcp_total_tools"]),
        "mcp_injected_tokens": _d(bs["mcp_injected_tokens"], as_["mcp_injected_tokens"]),
        "turns_200k_pct": _d(br["turns_200k_pct"], ar["turns_200k_pct"]),
        "cache_bust_pct_of_fresh": _d(br["cache_bust_pct_of_fresh"], ar["cache_bust_pct_of_fresh"]),
        "polling_turns": _d(bw["polling_turns"], aw["polling_turns"]),
        "shell_nonzero_pct_quality_guard": _d(br["shell_nonzero_pct"], ar["shell_nonzero_pct"]),
    }


def render_compact(report: dict[str, Any], diff_data: dict[str, Any] | None = None) -> str:
    st = report["static"]
    rt = report["runtime"]
    wf = report["workflow"]
    proj = wf["projected_savings"]
    lines = [
        f"[clean-yourself] agent={report['agent']} | health={wf['health_score']}/100 | sessions={rt['sessions_count']} | turns={rt['total_turns']:,}",
        f"Static: custom={st['custom_static_tokens']:,} tok/turn (rules={st['rules_always_tokens']}, skills={st['skills_injected_tokens']}[{st['skills_total_count']}], mcp={st['mcp_injected_tokens']}[{st['mcp_total_tools']} tools]) | T1_med={st['turn1_median_recent']:,} | zombies={st['zombie_skills_count']}({st['zombie_rate_pct']}%) | dups={len(st['duplicate_skills'])} | tombs={len(st['tombstone_skills'])}",
    ]
    if report["has_telemetry"]:
        lines.append(
            f"Runtime: fresh={rt['total_fresh_input']:,} | cache={rt['total_cache_read']:,} ({rt['cache_hit_pct']}%) | out={rt['total_output']:,} | >=200k={rt['turns_200k_pct']}% | cache_bust={rt['cache_bust_pct_of_fresh']}% (idle={rt['cache_bust_idle_events']}, short={rt['cache_bust_short_events']}) | shell_err={rt['shell_nonzero_pct']}% | think/vis={rt['thinking_visible_ratio']}x"
        )
        lines.append(
            f"Workflow: poll={wf['polling_turns']}t({wf['polling_fresh_pct']}% fresh) | direct_edits={wf['direct_source_edits']}({wf['direct_source_edit_out_pct']}% out) | explore={wf['main_explore_fresh_pct']}% fresh | disp_meta={wf['dispatch_meta_turns']}t | sub_inherit={wf['subagent_inherit_misses']}/{wf['subagent_total']} | hi_ctx_disp={wf['high_ctx_dispatches']}"
        )
    lines.append(
        f"Projected Savings: static -{proj['static_per_turn_tokens']:,} tok/turn (-{proj['static_per_turn_pct']}%) | total eq-cost -{proj['equivalent_cost_reduction_pct_low']}%..-{proj['equivalent_cost_reduction_pct_high']}%"
    )
    all_f = st["findings"] + rt["findings"] + wf["findings"]
    if all_f:
        lines.append("Top Findings:")
        for f in all_f[:6]:
            lines.append(f"  - [{f['priority']}/{f['id']}] {f['title']}")
    if diff_data:
        cs = diff_data["custom_static_tokens_per_turn"]
        hs = diff_data["health_score"]
        lines.append(
            f"Diff vs Baseline: health {hs['before']}->{hs['after']} ({hs['delta']:+}) | custom_static {cs['before']:,}->{cs['after']:,} ({cs['delta']:+,}, {cs['pct']:+}%)"
        )
    return "\n".join(lines)


def render_markdown(report: dict[str, Any], diff_data: dict[str, Any] | None = None) -> str:
    st = report["static"]
    rt = report["runtime"]
    wf = report["workflow"]
    proj = wf["projected_savings"]
    out = [
        f"# `clean-yourself` Audit Report — `{report['agent']}`",
        "",
        f"- **Health Score**: `{wf['health_score']} / 100`",
        f"- **Telemetry Window**: `{rt['sessions_count']}` sessions, `{rt['total_turns']:,}` turns",
        f"- **Projected Reduction**: Static **-{proj['static_per_turn_tokens']:,} tok/turn** | Equivalent Cost **-{proj['equivalent_cost_reduction_pct_low']}% ~ -{proj['equivalent_cost_reduction_pct_high']}%**",
        "",
        "## 1. Static Injection Layer",
        "| Component | Active Count | Tokens / Turn | Issues |",
        "|---|---:|---:|---|",
        f"| Always-on Rules | {st['rules_count']} | {st['rules_always_tokens']:,} | {len(st['plugin_always_rules'])} plugin always-on |",
        f"| Skills | {st['skills_total_count']} ({st['skills_user_count']} user) | {st['skills_injected_tokens']:,} | {st['zombie_skills_count']} zombies ({st['zombie_rate_pct']}%), {len(st['duplicate_skills'])} dup groups, {len(st['tombstone_skills'])} tombstones |",
        f"| Active MCPs | {st['mcp_active_count']} ({st['mcp_total_tools']} tools) | {st['mcp_injected_tokens']:,} | {len(st['low_roi_mcps'])} low-ROI |",
        f"| **Custom Static Total** | — | **{st['custom_static_tokens']:,}** | Recent Turn-1 median: `{st['turn1_median_recent']:,}` |",
        "",
    ]
    if report["has_telemetry"]:
        out.extend([
            "## 2. Runtime Physics & Workflow Layer",
            "| Metric | Value |",
            "|---|---:|",
            f"| Fresh Input / Cache Read / Output | `{rt['total_fresh_input']:,}` / `{rt['total_cache_read']:,}` / `{rt['total_output']:,}` |",
            f"| >=100k / >=200k Turn Share | `{rt['turns_100k_pct']}%` / `{rt['turns_200k_pct']}%` (max `{rt['max_context_seen']:,}`) |",
            f"| Cache Bust Share of Fresh Input | `{rt['cache_bust_pct_of_fresh']}%` (`{rt['cache_bust_idle_events']}` idle, `{rt['cache_bust_short_events']}` short-gap) |",
            f"| Polling Waste (`manage_task`/`schedule`) | `{wf['polling_turns']:,}` turns (`{wf['polling_fresh_tokens']:,}` fresh) |",
            f"| Main-Model Direct Source Edits | `{wf['direct_source_edits']:,}` (`{wf['direct_source_edit_out_pct']}%` of output) |",
            f"| Main-Model Exploration (`read_file`) | `{wf['main_explore_turns']:,}` turns (`{wf['main_explore_fresh_pct']}%` fresh) |",
            f"| Pre-Dispatch Ceremony / High-Ctx Dispatches | `{wf['dispatch_meta_turns']:,}` turns / `{wf['high_ctx_dispatches']}` |",
            f"| Subagent `inherit` Downgrade Misses | `{wf['subagent_inherit_misses']}` / `{wf['subagent_total']}` |",
            f"| Duplicate Re-Reads / Shell Non-Zero | `{rt['duplicate_file_rereads']:,}` / `{rt['shell_nonzero_pct']}%` |",
            "",
        ])
    if diff_data:
        out.extend([
            "## 3. Before vs After Diff",
            "| Metric | Before | After | Delta | Change |",
            "|---|---:|---:|---:|---:|",
        ])
        for k, v in diff_data.items():
            if isinstance(v, dict) and "before" in v:
                out.append(f"| `{k}` | {v['before']:,} | {v['after']:,} | {v['delta']:+,} | {v['pct']:+}% |")
        out.append("")
    all_f = st["findings"] + rt["findings"] + wf["findings"]
    if all_f:
        out.append("## Findings")
        for f in all_f:
            out.append(f"- **[{f['priority']} · {f['id']} · {f['severity']}]** {f['title']}")
    return "\n".join(out) + "\n"


def render_html(report: dict[str, Any], diff_data: dict[str, Any] | None = None) -> str:
    """Self-contained zero-CDN HTML diagnostic dashboard."""
    st = report["static"]
    rt = report["runtime"]
    wf = report["workflow"]
    proj = wf["projected_savings"]
    agent = html.escape(str(report["agent"]))
    all_f = st["findings"] + rt["findings"] + wf["findings"]
    finding_rows = "".join(
        f"<tr><td><span class='badge {html.escape(f['priority'])}'>{html.escape(f['priority'])}</span></td>"
        f"<td>{html.escape(f['id'])}</td><td>{html.escape(f['severity'])}</td><td>{html.escape(f['title'])}</td></tr>"
        for f in all_f
    )
    diff_block = ""
    if diff_data:
        drows = "".join(
            f"<tr><td><code>{html.escape(k)}</code></td><td>{v['before']:,}</td><td>{v['after']:,}</td>"
            f"<td>{v['delta']:+,}</td><td>{v['pct']:+}%</td></tr>"
            for k, v in diff_data.items()
            if isinstance(v, dict) and "before" in v
        )
        diff_block = f"<h2>Before vs After Benchmark</h2><table><tr><th>Metric</th><th>Before</th><th>After</th><th>Delta</th><th>%</th></tr>{drows}</table>"

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>clean-yourself Audit — {agent}</title>
<style>
body{{font-family:system-ui,-apple-system,sans-serif;background:#0f172a;color:#e2e8f0;margin:0;padding:24px;line-height:1.5}}
.wrap{{max-width:1040px;margin:0 auto}}
h1,h2{{color:#f8fafc}}
.cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:18px 0}}
.card{{background:#1e293b;border:1px solid #334155;border-radius:10px;padding:16px}}
.k{{font-size:12px;color:#94a3b8;text-transform:uppercase}}.v{{font-size:26px;font-weight:700;margin-top:4px;color:#38bdf8}}
table{{width:100%;border-collapse:collapse;background:#1e293b;border-radius:8px;overflow:hidden;margin:14px 0}}
th,td{{padding:10px 12px;border-bottom:1px solid #334155;text-align:left;font-size:14px}}
th{{background:#0f172a;color:#94a3b8}}
.badge{{padding:2px 8px;border-radius:999px;font-size:12px;font-weight:700}}
.P0{{background:#065f46;color:#6ee7b7}}.P1{{background:#7c2d12;color:#fdba74}}.P2{{background:#1e3a8a;color:#93c5fd}}
</style></head><body><div class="wrap">
<h1>clean-yourself Token Audit — {agent}</h1>
<div class="cards">
  <div class="card"><div class="k">Health Score</div><div class="v">{wf['health_score']} / 100</div></div>
  <div class="card"><div class="k">Custom Static / Turn</div><div class="v">{st['custom_static_tokens']:,}</div></div>
  <div class="card"><div class="k">&gt;=200k Turn Share</div><div class="v">{rt['turns_200k_pct']}%</div></div>
  <div class="card"><div class="k">Projected Savings</div><div class="v">-{proj['equivalent_cost_reduction_pct_low']}~{proj['equivalent_cost_reduction_pct_high']}%</div></div>
</div>
<h2>Diagnostic Findings</h2>
<table><tr><th>Priority</th><th>ID</th><th>Severity</th><th>Detail</th></tr>{finding_rows or '<tr><td colspan="4">No major issues detected.</td></tr>'}</table>
{diff_block}
</div></body></html>
"""
