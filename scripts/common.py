"""Shared zero-dependency utilities for clean-yourself."""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

CJK_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
SECRET_KEY_EXACT = {"env", "authorization", "cookie", "token", "secret", "password", "passwd", "api_key", "apikey"}
SECRET_KEY_SUBSTRS = (
    "api_key",
    "apikey",
    "access_token",
    "auth_token",
    "refresh_token",
    "secret",
    "password",
    "passwd",
    "authorization",
    "cookie",
    "bearer",
    "credential",
    "private_key",
)
METRIC_KEY_SUFFIXES = ("_tokens", "_tok", "_tokens_per_turn", "_count", "_pct", "_chars", "_bytes")
INLINE_SECRET_RE = re.compile(
    r"(?i)(bearer\s+[A-Za-z0-9._\-+/=]{8,}|sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9\-]{10,})"
)


def est_tokens(text: str | None) -> int:
    """Conservative token estimator for mixed CJK/ASCII text."""
    if not text:
        return 0
    cjk = len(CJK_RE.findall(text))
    other = len(text) - cjk
    return int(round(cjk * 0.85 + other * 0.26))


def redact_text(text: str) -> str:
    """Scrub obvious inline bearer/API tokens from text."""
    if not text:
        return ""
    return INLINE_SECRET_RE.sub("<REDACTED>", text)


def _is_secret_key(key: str) -> bool:
    kl = str(key).lower()
    if any(kl.endswith(suf) for suf in METRIC_KEY_SUFFIXES):
        return False
    if kl in SECRET_KEY_EXACT:
        return True
    return any(sub in kl for sub in SECRET_KEY_SUBSTRS)


def redact_secrets(obj: Any) -> Any:
    """Recursively redact sensitive dictionary fields without mutating input."""
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if _is_secret_key(str(k)):
                out[k] = "<REDACTED>"
            else:
                out[k] = redact_secrets(v)
        return out
    if isinstance(obj, list):
        return [redact_secrets(x) for x in obj]
    if isinstance(obj, str):
        return redact_text(obj)
    return obj


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Parse minimal YAML frontmatter from SKILL.md / .mdc files without PyYAML."""
    m = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", text, re.S)
    if not m:
        return {}, text
    fm_raw = m.group(1)
    body = text[m.end() :]
    meta: dict[str, str] = {}
    lines = fm_raw.splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i]
        km = re.match(r"^([A-Za-z0-9_\-]+)\s*:\s*(.*)$", ln)
        if not km:
            i += 1
            continue
        key = km.group(1).strip()
        val = km.group(2).strip()
        if val in (">", ">-", "|", "|-", ""):
            buf: list[str] = []
            i += 1
            while i < len(lines):
                nxt = lines[i]
                if nxt.startswith(" ") or nxt.startswith("\t") or nxt.strip() == "":
                    buf.append(nxt.strip())
                    i += 1
                else:
                    break
            sep = "\n" if val.startswith("|") else " "
            meta[key] = sep.join(x for x in buf if x).strip()
        else:
            if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
                val = val[1:-1]
            meta[key] = val
            i += 1
    return meta, body


def parse_skill_md(path: str | Path, source: str = "unknown") -> dict[str, Any]:
    """Read and measure a SKILL.md file."""
    p = Path(path)
    text = p.read_text(encoding="utf-8", errors="ignore")
    meta, _ = parse_frontmatter(text)
    name = meta.get("name") or p.parent.name
    desc = meta.get("description") or ""
    injected_line = f"- {name} ({p}): {desc}\n"
    low_desc = desc.lower()
    is_tombstone = any(tok in low_desc for tok in ("moved to ", "removed in ", "deprecated"))
    return {
        "source": source,
        "dir_name": p.parent.name,
        "name": name,
        "path": str(p),
        "description": desc,
        "desc_chars": len(desc),
        "desc_tokens": est_tokens(desc),
        "injected_tokens": est_tokens(injected_line),
        "full_tokens": est_tokens(text),
        "line_count": len(text.splitlines()),
        "is_tombstone": is_tombstone,
    }


def atomic_write_text(path: str | Path, content: str) -> None:
    """Atomically write UTF-8 text via temp file + os.replace."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".cy-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        os.replace(tmp, str(p))
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def atomic_write_json(path: str | Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def load_json_safe(path: str | Path, default: Any = None) -> Any:
    p = Path(path)
    if not p.is_file():
        return {} if default is None else default
    try:
        return json.loads(p.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return {} if default is None else default
