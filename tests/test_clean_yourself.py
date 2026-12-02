"""Isolated unit tests for clean-yourself (TC-01..TC-10)."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.adapters.antigravity import collect_antigravity
from scripts.adapters.claude_code import collect_claude_code
from scripts.adapters.codex_cli import collect_codex_cli
from scripts.adapters.generic_ide import collect_generic_ide
from scripts.adapters.zcode import collect_zcode
from scripts.analyzers.runtime_physics import analyze_runtime_physics
from scripts.analyzers.static_injection import analyze_static_injection
from scripts.analyzers.workflow_delegation import analyze_workflow_delegation
from scripts.common import est_tokens, parse_frontmatter, parse_skill_md, redact_secrets
from scripts.optimizers.backup import BackupManager
from scripts.optimizers.install_guardrails import GUARDRAIL_BLOCK_EN, GUARDRAIL_BLOCK_ZH, apply_guardrails
from scripts.optimizers.slim_rules_mcp import (
    mcp_profile_list,
    mcp_profile_off,
    mcp_profile_on,
    set_plugin_enabled,
    slim_rule_file,
)
from scripts.optimizers.slim_skills import optimize_skills, restore_skill


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _build_mock_antigravity(home: Path) -> None:
    _write(
        home / ".gemini" / "GEMINI.md",
        "<!-- shadow-memory:start -->\n## Shadow Memory\n- smem write\n<!-- shadow-memory:end -->\n\n"
        "# 本机记忆与知识库四域互斥路由\n1. Shadow Memory\n2. 本机总知识库\n",
    )
    _write(
        home / ".gemini" / "config" / "config.json",
        json.dumps({"plugins": {"off-plugin": {"enabled": False}, "on-plugin": {"enabled": True}}, "userSettings": {"k": 1}}),
    )
    _write(
        home / ".gemini" / "config" / "mcp_config.json",
        json.dumps({
            "mcpServers": {
                "tencent-docs": {"url": "https://docs.qq.com/openapi/mcp", "headers": {"Authorization": "Bearer SUPER_SECRET_TOKEN_123456"}},
                "insitu-bridge": {"command": "python", "args": ["-m", "insitu"]},
            }
        }),
    )
    # MCP schemas on disk
    for i in range(25):
        _write(home / ".gemini" / "antigravity" / "mcp" / "tencent-docs" / f"slide_tool_{i}.json", '{"name":"x"}')
    for i in range(2):
        _write(home / ".gemini" / "antigravity" / "mcp" / "insitu-bridge" / f"insitu_{i}.json", '{"name":"y"}')
    for i in range(10):
        _write(home / ".gemini" / "antigravity" / "mcp" / "off-plugin_srv" / f"off_{i}.json", '{"name":"z"}')

    # Plugins: one enabled, one disabled
    _write(home / ".gemini" / "config" / "plugins" / "on-plugin" / "plugin.json", '{"name":"on-plugin"}')
    _write(home / ".gemini" / "config" / "plugins" / "on-plugin" / "rules" / "AGENTS.md", "# On plugin rule\n" + "rule text " * 120)
    _write(home / ".gemini" / "config" / "plugins" / "on-plugin" / "skills" / "dup-plug" / "SKILL.md", "---\nname: dup-plug\ndescription: plugin skill\n---\nbody")
    _write(home / ".gemini" / "config" / "plugins" / "off-plugin" / "plugin.json", '{"name":"off-plugin"}')
    _write(home / ".gemini" / "config" / "plugins" / "off-plugin" / "rules" / "AGENTS.md", "# Off plugin rule\n" + "off " * 120)
    _write(home / ".gemini" / "config" / "plugins" / "off-plugin" / "skills" / "off-sk" / "SKILL.md", "---\nname: off-sk\ndescription: should not load\n---\nbody")

    # Skills in agents_global & gemini_config
    _write(home / ".agents" / "skills" / "active-one" / "SKILL.md", "---\nname: active-one\ndescription: >-\n  " + ("Long verbose active skill description with many trigger keywords. " * 10) + "\n---\nbody")
    _write(home / ".agents" / "skills" / "zombie-one" / "SKILL.md", "---\nname: zombie-one\ndescription: unused zombie skill\n---\nbody")
    _write(home / ".agents" / "skills" / "dup-plug" / "SKILL.md", "---\nname: dup-plug\ndescription: duplicate of plugin skill\n---\nbody")
    _write(home / ".agents" / "skills" / "tomb-one" / "SKILL.md", "---\nname: tomb-one\ndescription: Moved to new-one. Removed in v4.1.\n---\nbody")
    _write(home / ".gemini" / "config" / "skills" / "dup-local" / "SKILL.md", "---\nname: dup-local\ndescription: dup local\n---\n" + "body " * 50)
    _write(home / ".agents" / "skills" / "dup-local" / "SKILL.md", "---\nname: dup-local\ndescription: dup local\n---\n" + "body " * 50)

    # Synthetic transcript.jsonl
    tr = home / ".gemini" / "antigravity" / "brain" / "sess-001" / ".system_generated" / "logs" / "transcript.jsonl"
    events = [
        {
            "type": "PLANNER_RESPONSE", "created_at": "2026-12-01T10:00:00Z", "model": "gemini-4-neon-high",
            "input_tokens": 25000, "cache_read_tokens": 0, "output_tokens": 500, "thinking": "t" * 1200, "content": "c" * 300,
            "tool_calls": [
                {"name": "read_file", "arguments": {"Path": str(home / ".agents" / "skills" / "active-one" / "SKILL.md")}},
                {"name": "read_file", "arguments": {"Path": "C:/repo/app.py"}},
            ],
        },
        {"type": "GENERIC", "content": "x" * 5000},
        {
            "type": "PLANNER_RESPONSE", "created_at": "2026-12-01T10:00:30Z", "model": "gemini-4-neon-high",
            "input_tokens": 5000, "cache_read_tokens": 25000, "output_tokens": 800, "thinking": "t" * 1000, "content": "c" * 200,
            "tool_calls": [
                {"name": "read_file", "arguments": {"Path": "C:/repo/app.py"}},
                {"name": "edit_file", "arguments": {"Path": "C:/repo/app.py"}},
                {"name": "invoke_subagent", "arguments": {"TypeName": "research"}},
            ],
        },
        {"type": "SYSTEM_MESSAGE", "content": "sys notice"},
        {
            "type": "PLANNER_RESPONSE", "created_at": "2026-12-01T10:01:00Z", "model": "gemini-4-neon-high",
            "input_tokens": 210000, "cache_read_tokens": 0, "output_tokens": 400, "thinking": "t" * 800, "content": "c" * 200,
            "tool_calls": [
                {"name": "run_command", "arguments": {"CommandLine": "python zcode_dispatch.py list --cwd C:/repo"}},
                {"name": "run_command", "arguments": {"CommandLine": "python zcode_dispatch.py send --cwd C:/repo"}},
            ],
        },
        {"type": "GENERIC", "content": "Command exited with code 1\nParserError: Unexpected token"},
        {
            "type": "PLANNER_RESPONSE", "created_at": "2026-12-01T10:08:00Z", "model": "gemini-4-neon-high",
            "input_tokens": 220000, "cache_read_tokens": 0, "output_tokens": 200,
            "tool_calls": [{"name": "manage_task", "arguments": {"Action": "status"}}],
        },
        {
            "type": "PLANNER_RESPONSE", "created_at": "2026-12-01T10:09:00Z", "model": "gemini-4-neon-high",
            "input_tokens": 4000, "cache_read_tokens": 220000, "output_tokens": 150,
            "tool_calls": [{"name": "schedule", "arguments": {"DurationSeconds": 60}}],
        },
    ]
    _write(tr, "\n".join(json.dumps(e) for e in events) + "\n")


class TestCleanYourself(unittest.TestCase):
    def test_tc01_lean_skill_and_references(self) -> None:
        sk = REPO_ROOT / "SKILL.md"
        self.assertTrue(sk.is_file())
        info = parse_skill_md(sk, source="repo")
        self.assertEqual(info["name"], "clean-yourself")
        self.assertLessEqual(info["desc_tokens"], 70)
        self.assertLessEqual(info["line_count"], 120)
        for ref in ("agent-matrix.md", "bleed-hunting-guide.md", "delegation-playbook.md", "cache-safety-rules.md"):
            rp = REPO_ROOT / "references" / ref
            self.assertTrue(rp.is_file() and rp.stat().st_size > 100, f"missing ref {ref}")
        self.assertTrue((REPO_ROOT / "agents" / "openai.yaml").is_file())
        self.assertTrue((REPO_ROOT / "adapters-templates" / "cursor-clean-yourself.mdc").is_file())
        self.assertTrue((REPO_ROOT / "adapters-templates" / "claude-command-clean-yourself.md").is_file())

    def test_tc02_common_utils_and_redaction(self) -> None:
        self.assertGreater(est_tokens("Hello world test"), 0)
        self.assertGreater(est_tokens("你好世界测试"), 0)
        src = {"headers": {"Authorization": "Bearer abcdefgh12345678", "X-Ok": "1"}, "api_key": "sk-12345678901234567890", "env": {"A": "B"}}
        red = redact_secrets(src)
        self.assertEqual(src["api_key"], "sk-12345678901234567890")  # not mutated
        self.assertEqual(red["headers"]["Authorization"], "<REDACTED>")
        self.assertEqual(red["api_key"], "<REDACTED>")
        self.assertEqual(red["env"], "<REDACTED>")
        self.assertEqual(red["headers"]["X-Ok"], "1")
        meta, body = parse_frontmatter("---\nname: demo\ndescription: >-\n  line one\n  line two\n---\n# Body\n")
        self.assertEqual(meta["name"], "demo")
        self.assertEqual(meta["description"], "line one line two")
        self.assertIn("# Body", body)

    def test_tc03_antigravity_adapter(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _build_mock_antigravity(home)
            snap = collect_antigravity(home_dir=home, days=0)
            self.assertTrue(snap.detected)
            self.assertTrue(snap.has_telemetry)
            rule_srcs = {r.source for r in snap.rules}
            self.assertIn("plugin:on-plugin", rule_srcs)
            self.assertNotIn("plugin:off-plugin", rule_srcs)
            sk_names = {s.name for s in snap.skills}
            self.assertNotIn("off-sk", sk_names)
            mcp_names = {m.name for m in snap.mcps}
            self.assertIn("tencent-docs", mcp_names)
            self.assertNotIn("off-plugin_srv", mcp_names)
            self.assertEqual(len(snap.sessions), 1)
            self.assertEqual(len(snap.sessions[0].turns), 5)

    def test_tc04_other_adapters(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            ws = Path(td) / "ws"
            # Claude Code
            _write(home / ".claude" / "CLAUDE.md", "# Claude rules\n")
            _write(
                home / ".claude" / "projects" / "p1" / "s1.jsonl",
                json.dumps({"timestamp": "2026-12-01T10:00:00Z", "message": {"model": "claude-sonnet", "usage": {"input_tokens": 1000, "cache_read_input_tokens": 5000, "cache_creation_input_tokens": 200, "output_tokens": 300}}}) + "\n",
            )
            cs = collect_claude_code(home_dir=home, workspace_dir=ws, days=0)
            self.assertTrue(cs.detected and cs.has_telemetry)
            # Codex CLI
            _write(home / ".codex" / "AGENTS.md", "# Codex\n")
            _write(home / ".codex" / "config.toml", "[mcp_servers.demo]\ncommand = 'x'\n")
            _write(
                home / ".codex" / "sessions" / "2026" / "s1.jsonl",
                json.dumps({"timestamp": "2026-12-01T10:00:00Z", "payload": {"model": "gpt-6.2-sol", "usage": {"input_tokens": 8000, "cached_input_tokens": 5000, "output_tokens": 400}}}) + "\n",
            )
            xs = collect_codex_cli(home_dir=home, workspace_dir=ws, days=0)
            self.assertTrue(xs.detected and xs.has_telemetry)
            # ZCode
            _write(home / ".zcode" / "AGENTS.md", "# ZCode\n")
            zdb = home / ".zcode" / "db.sqlite"
            conn = sqlite3.connect(zdb)
            conn.execute("CREATE TABLE messages (session_id TEXT, model TEXT, input_tokens INT, output_tokens INT)")
            conn.execute("INSERT INTO messages VALUES ('s1', 'deepseek', 2000, 300)")
            conn.commit()
            conn.close()
            zs = collect_zcode(home_dir=home, workspace_dir=ws, days=0)
            self.assertTrue(zs.detected and zs.has_telemetry)
            # Generic IDE (Cursor + Windsurf + Cline + Copilot)
            _write(ws / ".cursor" / "rules" / "style.mdc", "---\nalwaysApply: true\n---\nUse strict TS.")
            _write(ws / ".windsurfrules", "# Windsurf rules\n")
            _write(ws / ".clinerules" / "perf.md", "# Cline rule\n")
            _write(ws / ".github" / "copilot-instructions.md", "# Copilot\n")
            gs = collect_generic_ide(home_dir=home, workspace_dir=ws, days=0)
            self.assertTrue(gs.detected)
            self.assertEqual(len(gs.rules), 4)
            # Test --all multi-agent scan
            cp_all = subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "scripts" / "audit.py"), "--all", "--home", str(home), "--workspace", str(ws), "--days", "0", "--format", "json"],
                capture_output=True, text=True, check=True,
            )
            agents_found = [a["agent"] for a in json.loads(cp_all.stdout)["agents"]]
            self.assertIn("claude_code", agents_found)
            self.assertIn("codex_cli", agents_found)
            self.assertIn("zcode", agents_found)
            self.assertIn("generic_ide", agents_found)

    def test_tc05_3d_analyzers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _build_mock_antigravity(home)
            snap = collect_antigravity(home_dir=home, days=0)
            st = analyze_static_injection(snap)
            rt = analyze_runtime_physics(snap)
            wf = analyze_workflow_delegation(snap, st, rt)
            self.assertIn("dup-plug", st["duplicate_skills"])
            self.assertEqual(len(st["tombstone_skills"]), 1)
            self.assertGreaterEqual(st["zombie_skills_count"], 1)
            self.assertEqual(len(st["low_roi_mcps"]), 1)
            self.assertGreater(rt["turns_200k_pct"], 0)
            self.assertEqual(rt["cache_bust_idle_events"], 1)
            self.assertEqual(rt["cache_bust_short_events"], 1)
            self.assertEqual(rt["duplicate_file_rereads"], 1)
            self.assertEqual(rt["shell_nonzero"], 1)
            self.assertEqual(wf["polling_turns"], 2)
            self.assertEqual(wf["direct_source_edits"], 1)
            self.assertEqual(wf["subagent_inherit_misses"], 1)
            self.assertTrue(0 <= wf["health_score"] <= 100)

    def test_tc06_audit_cli_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            _build_mock_antigravity(home)
            base_json = Path(td) / "baseline.json"
            html_out = Path(td) / "report.html"
            cp = subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "scripts" / "audit.py"), "--agent", "antigravity", "--home", str(home), "--days", "0", "--format", "compact", "--save-baseline", str(base_json), "--html", str(html_out)],
                capture_output=True, text=True, check=True,
            )
            self.assertLessEqual(est_tokens(cp.stdout), 850)
            self.assertNotIn("SUPER_SECRET_TOKEN_123456", cp.stdout)
            self.assertTrue(base_json.is_file())
            html_txt = html_out.read_text(encoding="utf-8")
            self.assertIn("<html", html_txt)
            self.assertNotIn("http://", html_txt)
            # Modify home to reduce static cost & run --diff
            set_plugin_enabled("on-plugin", False, home_dir=home, apply=True)
            cp2 = subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "scripts" / "audit.py"), "--agent", "antigravity", "--home", str(home), "--days", "0", "--diff", str(base_json), "--format", "json"],
                capture_output=True, text=True, check=True,
            )
            diff_obj = json.loads(cp2.stdout)["diff"]
            self.assertLess(diff_obj["custom_static_tokens_per_turn"]["delta"], 0)

    def test_tc07_backup_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            f1 = _write(home / "a.txt", "original")
            d1 = home / "dir_a"
            _write(d1 / "x.txt", "inside")
            d2 = home / "dir_b"
            f_new = home / "created.txt"

            bm = BackupManager(home_dir=home, tag="test")
            bm.backup_file(f1)
            f1.write_text("mutated", encoding="utf-8")
            import shutil as _shutil
            _shutil.move(str(d1), str(d2))
            bm.record_dir_move(d1, d2)
            _write(f_new, "temp")
            bm.record_file_created(f_new)
            ts = bm.finalize()
            self.assertIsNotNone(ts)

            BackupManager.rollback(ts, home_dir=home)
            self.assertEqual(f1.read_text(encoding="utf-8"), "original")
            self.assertTrue((d1 / "x.txt").is_file())
            self.assertFalse(d2.exists())
            self.assertFalse(f_new.exists())

    def test_tc08_slim_skills_dry_apply_restore(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _build_mock_antigravity(home)
            dry = optimize_skills(home_dir=home, days=0, apply=False)
            self.assertFalse(dry["applied"])
            self.assertTrue((home / ".agents" / "skills" / "zombie-one").is_dir())
            res = optimize_skills(home_dir=home, days=0, keep_names={"active-one"}, apply=True)
            self.assertTrue(res["applied"])
            self.assertFalse((home / ".agents" / "skills" / "zombie-one").exists())
            self.assertFalse((home / ".agents" / "skills" / "tomb-one").exists())
            self.assertTrue((home / ".agents" / "skills" / "active-one").is_dir())
            self.assertTrue((home / ".agents" / "skills-archive" / "INDEX.md").is_file())
            # Description compressed
            self.assertGreaterEqual(res["compressed_count"], 1)
            # Restore zombie-one
            restore_skill("zombie-one", home_dir=home)
            self.assertTrue((home / ".agents" / "skills" / "zombie-one" / "SKILL.md").is_file())

    def test_tc08b_windows_backslash_yaml_safe(self) -> None:
        from scripts.optimizers.slim_skills import _replace_frontmatter_description
        with tempfile.TemporaryDirectory() as td:
            sk = _write(
                Path(td) / "SKILL.md",
                "---\nname: win-path\ndescription: " + ("very long description " * 20) + "\n---\n# body\n",
            )
            ok, _, _ = _replace_frontmatter_description(sk, r"Path D:\workspace\project and 'quotes' + \"dq\"")
            self.assertTrue(ok)
            raw = sk.read_text(encoding="utf-8")
            self.assertIn(r"D:\\workspace\\project", raw)
            for ln in raw.splitlines():
                if ln.startswith("description: "):
                    parsed = json.loads(ln[len("description: "):])
                    self.assertIn(r"D:\workspace\project", parsed)

    def test_tc09_mcp_profiles_and_plugins(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _build_mock_antigravity(home)
            off = mcp_profile_off("tencent-docs", home_dir=home, apply=True)
            self.assertEqual(off["config_preview"]["headers"]["Authorization"], "<REDACTED>")
            lst = mcp_profile_list(home_dir=home)
            self.assertNotIn("tencent-docs", lst["active_servers"])
            self.assertIn("tencent-docs", lst["archived_profiles"])
            mcp_profile_on("tencent-docs", home_dir=home, apply=True)
            raw_cfg = json.loads((home / ".gemini" / "config" / "mcp_config.json").read_text(encoding="utf-8"))
            self.assertEqual(raw_cfg["mcpServers"]["tencent-docs"]["headers"]["Authorization"], "Bearer SUPER_SECRET_TOKEN_123456")

            set_plugin_enabled("on-plugin", False, home_dir=home, apply=True)
            cfg = json.loads((home / ".gemini" / "config" / "config.json").read_text(encoding="utf-8"))
            self.assertFalse(cfg["plugins"]["on-plugin"]["enabled"])
            self.assertEqual(cfg["userSettings"]["k"], 1)

    def test_tc10_guardrails_and_slim_rule(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _build_mock_antigravity(home)
            gpath = home / ".gemini" / "GEMINI.md"
            self.assertLessEqual(est_tokens(GUARDRAIL_BLOCK_EN), 220)
            self.assertLessEqual(est_tokens(GUARDRAIL_BLOCK_ZH), 220)
            r1 = apply_guardrails(gpath, home_dir=home, lang="en", apply=True)
            self.assertEqual(r1["action"], "insert")
            txt1 = gpath.read_text(encoding="utf-8")
            self.assertIn("<!-- shadow-memory:start -->", txt1)
            self.assertIn("<!-- clean-yourself:start -->", txt1)
            # Idempotent re-run
            r2 = apply_guardrails(gpath, home_dir=home, lang="en", apply=True)
            self.assertFalse(r2["changed"])
            # Generic slim_rule_file preserves managed blocks
            sg = slim_rule_file(gpath, home_dir=home, apply=True)
            self.assertTrue(sg["ok"])
            txt2 = gpath.read_text(encoding="utf-8")
            self.assertIn("<!-- shadow-memory:start -->", txt2)
            self.assertIn("<!-- clean-yourself:start -->", txt2)
            # Remove guardrail only
            apply_guardrails(gpath, home_dir=home, apply=True, remove=True)
            txt3 = gpath.read_text(encoding="utf-8")
            self.assertIn("<!-- shadow-memory:start -->", txt3)
            self.assertNotIn("<!-- clean-yourself:start -->", txt3)

    def test_tc11_claude_cursor_mcp_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _write(home / ".claude" / "settings.json", json.dumps({"mcpServers": {"heavy": {"command": "npx", "env": {"API_KEY": "secret123"}}}}))
            off = mcp_profile_off("heavy", home_dir=home, agent="claude", apply=True)
            self.assertEqual(off["config_preview"]["env"], "<REDACTED>")
            self.assertNotIn("heavy", mcp_profile_list(home_dir=home, agent="claude")["active_servers"])
            mcp_profile_on("heavy", home_dir=home, agent="claude", apply=True)
            self.assertIn("heavy", mcp_profile_list(home_dir=home, agent="claude")["active_servers"])


if __name__ == "__main__":
    unittest.main()
