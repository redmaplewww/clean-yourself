#!/usr/bin/env python3
"""Safe, reversible Skill deduplication, zombie cold-archiving, and YAML-safe description slimming."""
from __future__ import annotations

import argparse
import collections
import json
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.adapters.antigravity import collect_antigravity
from scripts.common import atomic_write_text, est_tokens, load_json_safe, parse_frontmatter
from scripts.optimizers.backup import BackupManager


def _safe_move_dir(src: Path, dst: Path) -> None:
    for attempt in range(5):
        try:
            shutil.move(str(src), str(dst))
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))


def _auto_compress_description(desc: str, max_chars: int = 180) -> str:
    """Generic safe description compressor preserving leading trigger sentence(s)."""
    clean = re.sub(r"\s+", " ", desc).strip()
    if len(clean) <= max_chars:
        return clean
    cut = clean[:max_chars]
    for sep in ("。", ". ", "；", "; "):
        pos = cut.rfind(sep)
        if pos >= int(max_chars * 0.55):
            return cut[: pos + len(sep)].strip()
    return cut.rstrip(" ,，、") + "..."


def _replace_frontmatter_description(skill_md: Path, new_desc: str) -> tuple[bool, int, int]:
    """Replace YAML frontmatter description using JSON-escaped double quotes (valid YAML 1.2)."""
    text = skill_md.read_text(encoding="utf-8", errors="ignore")
    m = re.match(r"^(---\s*\r?\n)(.*?)(\r?\n---\s*(?:\r?\n|$))", text, re.S)
    if not m:
        return False, 0, 0
    fm_body = m.group(2)
    meta, _ = parse_frontmatter(text)
    old_desc = meta.get("description", "")
    old_tok = est_tokens(old_desc)
    new_tok = est_tokens(new_desc)
    if not old_desc or new_tok >= old_tok:
        return False, old_tok, new_tok

    lines = fm_body.splitlines()
    out_lines: list[str] = []
    i = 0
    replaced = False
    while i < len(lines):
        ln = lines[i]
        if re.match(r"^description\s*:", ln):
            out_lines.append(f"description: {json.dumps(new_desc, ensure_ascii=False)}")
            replaced = True
            i += 1
            while i < len(lines) and (lines[i].startswith(" ") or lines[i].startswith("\t") or lines[i].strip() == ""):
                i += 1
        else:
            out_lines.append(ln)
            i += 1
    if not replaced:
        return False, old_tok, new_tok
    new_text = m.group(1) + "\n".join(out_lines) + m.group(3) + text[m.end() :]
    atomic_write_text(skill_md, new_text)
    return True, old_tok, new_tok


def _write_archive_index(archive_dir: Path) -> None:
    archive_dir.mkdir(parents=True, exist_ok=True)
    rows = [
        "# Cold-Archived Skills Index (`clean-yourself`)",
        "",
        "These skills were cold-archived (never deleted) because they had 0 usage or were duplicates/tombstones.",
        "Restore any skill with: `python scripts/optimizers/slim_skills.py --restore <dir_name>`",
        "",
        "| Dir Name | Skill Name | Summary |",
        "|---|---|---|",
    ]
    for entry in sorted(archive_dir.iterdir(), key=lambda p: p.name.lower()):
        sk = entry / "SKILL.md"
        if entry.is_dir() and sk.is_file():
            meta, _ = parse_frontmatter(sk.read_text(encoding="utf-8", errors="ignore"))
            nm = meta.get("name", entry.name).replace("|", "/")
            desc = re.sub(r"\s+", " ", meta.get("description", ""))[:90].replace("|", "/")
            rows.append(f"| `{entry.name}` | `{nm}` | {desc} |")
    atomic_write_text(archive_dir / "INDEX.md", "\n".join(rows) + "\n")


def optimize_skills(
    *,
    home_dir: str | Path | None = None,
    archive_dir: str | Path | None = None,
    keep_names: set[str] | None = None,
    descriptions_map: dict[str, str] | None = None,
    days: int = 30,
    compress_descriptions: bool = True,
    apply: bool = False,
) -> dict[str, Any]:
    home = Path(home_dir) if home_dir else Path.home()
    arch = Path(archive_dir) if archive_dir else (home / ".agents" / "skills-archive")
    keep = {k.strip().lower() for k in (keep_names or set()) if k.strip()} | {"clean-yourself"}
    custom_descs = descriptions_map or {}

    snap = collect_antigravity(home_dir=home, days=days)
    user_skills = [s for s in snap.skills if s.source in ("agents_global", "gemini_config")]
    plugin_skill_names = {s.name for s in snap.skills if s.source.startswith("plugin:")}
    pdir = home / ".gemini" / "config" / "plugins"
    if pdir.is_dir():
        for p in pdir.iterdir():
            ps = p / "skills"
            if ps.is_dir():
                for sd in ps.iterdir():
                    if (sd / "SKILL.md").is_file():
                        meta, _ = parse_frontmatter((sd / "SKILL.md").read_text(encoding="utf-8", errors="ignore"))
                        plugin_skill_names.add(meta.get("name") or sd.name)

    by_name: dict[str, list[Any]] = collections.defaultdict(list)
    for s in user_skills:
        by_name[s.name].append(s)

    to_archive: list[dict[str, Any]] = []
    archived_paths: set[str] = set()

    # 1. Duplicate resolution
    for nm, copies in by_name.items():
        if nm in plugin_skill_names:
            for c in copies:
                to_archive.append({"reason": "duplicate_of_plugin", "name": c.name, "dir": c.dir_name, "source": c.source, "skill_dir": str(Path(c.path).parent), "saved_tok": c.injected_tokens})
                archived_paths.add(c.path)
            continue
        if len(copies) > 1:
            ag = [c for c in copies if c.source == "agents_global"]
            gc = [c for c in copies if c.source == "gemini_config"]
            if ag and gc:
                loser = ag[0] if gc[0].full_tokens > ag[0].full_tokens + 100 else gc[0]
                to_archive.append({"reason": "duplicate_skill", "name": loser.name, "dir": loser.dir_name, "source": loser.source, "skill_dir": str(Path(loser.path).parent), "saved_tok": loser.injected_tokens})
                archived_paths.add(loser.path)

    # 2. Tombstones & zero-usage zombies
    kept_active: list[Any] = []
    for s in user_skills:
        if s.path in archived_paths:
            continue
        if s.is_tombstone:
            to_archive.append({"reason": "tombstone", "name": s.name, "dir": s.dir_name, "source": s.source, "skill_dir": str(Path(s.path).parent), "saved_tok": s.injected_tokens})
            archived_paths.add(s.path)
            continue
        if s.name.lower() in keep or s.dir_name.lower() in keep:
            kept_active.append(s)
            continue
        if snap.has_telemetry and s.usage_hits == 0:
            to_archive.append({"reason": "zero_usage_zombie", "name": s.name, "dir": s.dir_name, "source": s.source, "skill_dir": str(Path(s.path).parent), "saved_tok": s.injected_tokens})
            archived_paths.add(s.path)
        else:
            kept_active.append(s)

    # 3. Description compression plan for kept active skills
    to_compress: list[dict[str, Any]] = []
    if compress_descriptions:
        for s in kept_active:
            if s.desc_tokens > 80:
                new_desc = custom_descs.get(s.name) or _auto_compress_description(s.description)
                new_tok = est_tokens(new_desc)
                if new_tok < s.desc_tokens:
                    to_compress.append({
                        "name": s.name,
                        "path": s.path,
                        "old_tok": s.desc_tokens,
                        "new_tok": new_tok,
                        "saved_tok": s.desc_tokens - new_tok,
                        "new_desc": new_desc,
                    })

    backup_ts = None
    if apply:
        bm = BackupManager(home_dir=home, tag="slim-skills")
        arch.mkdir(parents=True, exist_ok=True)
        for item in to_archive:
            src_dir = Path(item["skill_dir"])
            if not src_dir.is_dir():
                continue
            dst_name = src_dir.name
            dst_dir = arch / dst_name
            if dst_dir.exists():
                dst_dir = arch / f"{dst_name}__{item['source']}"
                idx = 1
                while dst_dir.exists():
                    dst_dir = arch / f"{dst_name}__{item['source']}_{idx}"
                    idx += 1
            _safe_move_dir(src_dir, dst_dir)
            bm.record_dir_move(src_dir, dst_dir)
            item["archived_to"] = str(dst_dir)

        for comp in to_compress:
            p = Path(comp["path"])
            if p.is_file():
                bm.backup_file(p)
                _replace_frontmatter_description(p, comp["new_desc"])

        _write_archive_index(arch)
        backup_ts = bm.finalize()

    total_saved = sum(x["saved_tok"] for x in to_archive) + sum(x["saved_tok"] for x in to_compress)
    return {
        "applied": apply,
        "backup_timestamp": backup_ts,
        "archive_dir": str(arch),
        "archived_count": len(to_archive),
        "compressed_count": len(to_compress),
        "kept_active_count": len(kept_active),
        "est_saved_tokens_per_turn": total_saved,
        "archived": to_archive,
        "compressed": [{k: v for k, v in c.items() if k != "new_desc"} for c in to_compress],
        "kept_active": [s.name for s in kept_active],
    }


def restore_skill(name: str, home_dir: str | Path | None = None, archive_dir: str | Path | None = None) -> dict[str, Any]:
    home = Path(home_dir) if home_dir else Path.home()
    arch = Path(archive_dir) if archive_dir else (home / ".agents" / "skills-archive")
    target_root = home / ".agents" / "skills"
    cand = arch / name
    if not cand.is_dir():
        for entry in arch.iterdir() if arch.is_dir() else []:
            if entry.is_dir() and (entry.name.lower() == name.lower() or entry.name.lower().startswith(name.lower() + "__")):
                cand = entry
                break
            sk = entry / "SKILL.md"
            if entry.is_dir() and sk.is_file():
                meta, _ = parse_frontmatter(sk.read_text(encoding="utf-8", errors="ignore"))
                if (meta.get("name") or "").lower() == name.lower():
                    cand = entry
                    break
    if not cand.is_dir():
        raise FileNotFoundError(f"Archived skill not found: {name} in {arch}")
    dst_name = cand.name.split("__")[0]
    dst = target_root / dst_name
    if dst.exists():
        raise FileExistsError(f"Destination skill already exists: {dst}")
    target_root.mkdir(parents=True, exist_ok=True)
    _safe_move_dir(cand, dst)
    _write_archive_index(arch)
    return {"ok": True, "restored": dst_name, "path": str(dst)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Optimize skills (dedup, cold-archive zombies, slim descriptions)")
    parser.add_argument("--home", default=None)
    parser.add_argument("--archive-dir", default=None)
    parser.add_argument("--keep", default="", help="Comma-separated skill names to force keep")
    parser.add_argument("--descriptions-map", default=None, help="Optional JSON file mapping skill_name -> slim description")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--no-compress", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Preview only (default)")
    parser.add_argument("--apply", action="store_true", help="Execute with automatic backup")
    parser.add_argument("--restore", default=None, help="Restore an archived skill by name")
    args = parser.parse_args(argv)

    if args.restore:
        print(json.dumps(restore_skill(args.restore, args.home, args.archive_dir), ensure_ascii=False, indent=2))
        return 0

    keep_set = {x.strip() for x in args.keep.split(",") if x.strip()}
    desc_map = load_json_safe(args.descriptions_map, {}) if args.descriptions_map else {}
    res = optimize_skills(
        home_dir=args.home,
        archive_dir=args.archive_dir,
        keep_names=keep_set,
        descriptions_map=desc_map if isinstance(desc_map, dict) else {},
        days=args.days,
        compress_descriptions=not args.no_compress,
        apply=bool(args.apply) and not bool(args.dry_run),
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
