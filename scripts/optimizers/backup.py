#!/usr/bin/env python3
"""Atomic backup and rollback manager for clean-yourself optimizers."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.common import atomic_write_json, load_json_safe


class BackupManager:
    def __init__(self, home_dir: str | Path | None = None, tag: str = ""):
        self.home = Path(home_dir) if home_dir else Path.home()
        self.base_dir = self.home / ".clean-yourself" / "backups"
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        if tag:
            ts = f"{ts}-{tag}"
        # Avoid same-second collision
        cand = self.base_dir / ts
        idx = 1
        while cand.exists():
            cand = self.base_dir / f"{ts}-{idx}"
            idx += 1
        self.timestamp = cand.name
        self.backup_dir = cand
        self.ops: list[dict[str, Any]] = []
        self._file_seq = 0

    def _ensure_dir(self) -> None:
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def backup_file(self, src: str | Path) -> None:
        p = Path(src)
        if not p.is_file():
            self.record_file_created(p)
            return
        self._ensure_dir()
        self._file_seq += 1
        rel = f"{self._file_seq:03d}_{p.name}"
        shutil.copy2(p, self.backup_dir / rel)
        self.ops.append({"op": "file_copy", "src": str(p), "bak": rel})

    def record_dir_move(self, src: str | Path, dst: str | Path) -> None:
        self._ensure_dir()
        self.ops.append({"op": "dir_move", "src": str(Path(src)), "dst": str(Path(dst))})

    def record_file_created(self, path: str | Path) -> None:
        self._ensure_dir()
        self.ops.append({"op": "file_created", "path": str(Path(path))})

    def finalize(self) -> str | None:
        if not self.ops:
            return None
        self._ensure_dir()
        manifest = {
            "timestamp": self.timestamp,
            "backup_dir": str(self.backup_dir),
            "ops": self.ops,
        }
        atomic_write_json(self.backup_dir / "manifest.json", manifest)
        return self.timestamp

    @classmethod
    def list_backups(cls, home_dir: str | Path | None = None) -> list[dict[str, Any]]:
        home = Path(home_dir) if home_dir else Path.home()
        base = home / ".clean-yourself" / "backups"
        if not base.is_dir():
            return []
        out: list[dict[str, Any]] = []
        for entry in sorted(base.iterdir(), key=lambda p: p.name, reverse=True):
            mf = entry / "manifest.json"
            if entry.is_dir() and mf.is_file():
                data = load_json_safe(mf, {})
                ops = data.get("ops") or data.get("files") or []
                out.append({"timestamp": entry.name, "ops_count": len(ops), "path": str(entry)})
        return out

    @classmethod
    def rollback(cls, timestamp: str, home_dir: str | Path | None = None) -> dict[str, Any]:
        home = Path(home_dir) if home_dir else Path.home()
        bdir = home / ".clean-yourself" / "backups" / timestamp
        mf = bdir / "manifest.json"
        if not mf.is_file():
            raise FileNotFoundError(f"Backup manifest not found: {mf}")
        data = load_json_safe(mf, {})
        ops = list(data.get("ops") or [])
        # Legacy format compatibility ("files" list)
        if not ops and isinstance(data.get("files"), list):
            ops = [{"op": "file_copy", "src": x["src"], "bak": x["bak"]} for x in data["files"]]

        restored = 0
        # Replay in reverse order
        for op in reversed(ops):
            kind = op.get("op")
            if kind == "file_copy":
                bak_path = bdir / op["bak"]
                src_path = Path(op["src"])
                if bak_path.is_file():
                    src_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(bak_path, src_path)
                    restored += 1
            elif kind == "dir_move":
                src_path = Path(op["src"])
                dst_path = Path(op["dst"])
                if dst_path.is_dir() and not src_path.exists():
                    src_path.parent.mkdir(parents=True, exist_ok=True)
                    for attempt in range(5):
                        try:
                            shutil.move(str(dst_path), str(src_path))
                            break
                        except PermissionError:
                            if attempt == 4:
                                raise
                            time.sleep(0.05 * (attempt + 1))
                    restored += 1
            elif kind == "file_created":
                p = Path(op["path"])
                if p.is_file():
                    p.unlink()
                    restored += 1
        return {"ok": True, "timestamp": timestamp, "restored_ops": restored}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="clean-yourself backup & rollback manager")
    parser.add_argument("--home", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    p_rb = sub.add_parser("rollback")
    p_rb.add_argument("timestamp")
    args = parser.parse_args(argv)

    if args.cmd == "list":
        print(json.dumps(BackupManager.list_backups(args.home), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "rollback":
        res = BackupManager.rollback(args.timestamp, args.home)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
