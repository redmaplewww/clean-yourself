#!/usr/bin/env python3
"""Unified 3D token-audit CLI for mainstream AI coding agents."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.adapters.antigravity import collect_antigravity
from scripts.adapters.base import AgentSnapshot
from scripts.adapters.claude_code import collect_claude_code
from scripts.adapters.codex_cli import collect_codex_cli
from scripts.adapters.generic_ide import collect_generic_ide
from scripts.adapters.zcode import collect_zcode
from scripts.analyzers.runtime_physics import analyze_runtime_physics
from scripts.analyzers.static_injection import analyze_static_injection
from scripts.analyzers.workflow_delegation import analyze_workflow_delegation
from scripts.common import atomic_write_json, atomic_write_text, load_json_safe, redact_secrets
from scripts.report import compute_diff, render_compact, render_html, render_markdown

ADAPTERS = {
    "antigravity": collect_antigravity,
    "claude": collect_claude_code,
    "codex": collect_codex_cli,
    "zcode": collect_zcode,
    "generic": collect_generic_ide,
}


def _snapshot_to_report(snap: AgentSnapshot, days: int) -> dict[str, Any]:
    static_res = analyze_static_injection(snap)
    runtime_res = analyze_runtime_physics(snap)
    workflow_res = analyze_workflow_delegation(snap, static_res, runtime_res)
    payload = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "agent": snap.agent_name,
        "detected": snap.detected,
        "has_telemetry": snap.has_telemetry,
        "days_filter": days,
        "static": static_res,
        "runtime": runtime_res,
        "workflow": workflow_res,
        "notes": snap.notes,
    }
    return redact_secrets(payload)


def run_audit(
    agent: str = "auto",
    home_dir: str | Path | None = None,
    workspace_dir: str | Path | None = None,
    days: int = 14,
) -> dict[str, Any]:
    snap: AgentSnapshot | None = None
    if agent == "auto":
        for key in ("antigravity", "claude", "codex", "zcode", "generic"):
            cand = ADAPTERS[key](home_dir=home_dir, workspace_dir=workspace_dir, days=days)
            if cand.detected:
                snap = cand
                break
        if snap is None:
            snap = collect_generic_ide(home_dir=home_dir, workspace_dir=workspace_dir, days=days)
    else:
        if agent not in ADAPTERS:
            raise ValueError(f"Unsupported agent: {agent}")
        snap = ADAPTERS[agent](home_dir=home_dir, workspace_dir=workspace_dir, days=days)
    return _snapshot_to_report(snap, days)


def run_audit_all(
    home_dir: str | Path | None = None,
    workspace_dir: str | Path | None = None,
    days: int = 14,
) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    for key in ("antigravity", "claude", "codex", "zcode", "generic"):
        snap = ADAPTERS[key](home_dir=home_dir, workspace_dir=workspace_dir, days=days)
        if snap.detected:
            reports.append(_snapshot_to_report(snap, days))
    return reports


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="clean-yourself 3D token consumption auditor")
    parser.add_argument("--agent", choices=("auto", "antigravity", "claude", "codex", "zcode", "generic"), default="auto")
    parser.add_argument("--all", action="store_true", dest="scan_all", help="Audit all detected agents on this machine")
    parser.add_argument("--days", type=int, default=14, help="Lookback window in days (0=all)")
    parser.add_argument("--home", default=None, help="Override home dir (for isolated testing)")
    parser.add_argument("--workspace", default=None, help="Override workspace dir")
    parser.add_argument("--format", choices=("compact", "json", "markdown"), default="compact")
    parser.add_argument("--save-baseline", default=None, help="Save audit JSON baseline to path")
    parser.add_argument("--diff", default=None, help="Compare current audit against baseline JSON path")
    parser.add_argument("--html", default=None, help="Write standalone HTML report to path")
    args = parser.parse_args(argv)

    if args.scan_all:
        reps = run_audit_all(home_dir=args.home, workspace_dir=args.workspace, days=args.days)
        if args.format == "json":
            print(json.dumps(redact_secrets({"agents": reps}), ensure_ascii=False, indent=2))
        elif args.format == "markdown":
            print("\n---\n".join(render_markdown(r) for r in reps) if reps else "No supported agents detected.")
        else:
            print("\n---\n".join(render_compact(r) for r in reps) if reps else "No supported agents detected.")
        return 0

    rep = run_audit(agent=args.agent, home_dir=args.home, workspace_dir=args.workspace, days=args.days)

    diff_data = None
    if args.diff:
        base = load_json_safe(args.diff, None)
        if not isinstance(base, dict) or "static" not in base:
            print(f"ERROR: invalid baseline file: {args.diff}", file=sys.stderr)
            return 2
        diff_data = compute_diff(base, rep)

    if args.save_baseline:
        atomic_write_json(args.save_baseline, rep)

    if args.html:
        atomic_write_text(args.html, render_html(rep, diff_data))

    if args.format == "json":
        out_obj = {"report": rep, "diff": diff_data} if diff_data else rep
        print(json.dumps(redact_secrets(out_obj), ensure_ascii=False, indent=2))
    elif args.format == "markdown":
        print(render_markdown(rep, diff_data))
    else:
        print(render_compact(rep, diff_data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
