#!/usr/bin/env python3
"""settings_store.py - read/write user settings in setting.txt (pure stdlib).

Setting file schema (key=value, one per line; comments/blank/unknown lines kept):
    limit=64                   # translation log snippet length (existing)
    port=8080                  # local proxy port (default 8080; env var overrides)
    tray_confirm_close=1       # 1: ask before closing window to tray; 0: hide silently

Writes are atomic (temp file in same directory + os.replace) and preserve every
line this module does not own. Invalid values are never written.
"""
from __future__ import annotations

import os
import re

DEFAULT_PORT = 8080
MIN_PORT = 1024
MAX_PORT = 65535
DEFAULTS = {"port": DEFAULT_PORT, "tray_confirm_close": 1}

_KV = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.-]*)\s*=\s*(.*?)\s*$")


def parse_settings_lines(lines) -> dict[str, str]:
    """Return known/unknown key=value pairs (last occurrence wins)."""
    out: dict[str, str] = {}
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        m = _KV.match(line)
        if not m:
            continue
        out[m.group(1).strip().lower()] = m.group(2).strip()
    return out


def _make_parser(path_getter, fallback: str):
    return path_getter


def valid_port(value) -> int | None:
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return n if MIN_PORT <= n <= MAX_PORT else None


def _read_file(path: str):
    """Return (lines, found_ids) preserving original line endings."""
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return f.readlines()


def load(paths: list[str]) -> dict[str, object]:
    """Merge settings files (first = user settings, later = defaults). Unknown keys kept in .raw."""
    merged: dict[str, object] = {"port": DEFAULT_PORT, "tray_confirm_close": 1}
    raw_all: dict[str, str] = {}
    for p in reversed(list(paths)):  # defaults first, then user overrides
        if not p or not os.path.isfile(p):
            continue
        try:
            raw_all.update(parse_settings_lines(_read_file(p)))
        except OSError:
            continue
    port = valid_port(raw_all.get("port"))
    if port is None:
        port = DEFAULT_PORT
    merged["port"] = port
    flag = str(raw_all.get("tray_confirm_close", "1")).strip().lower()
    merged["tray_confirm_close"] = 0 if flag in ("0", "false", "no", "off") else (1 if flag in ("1", "true", "yes", "on") else 1)
    merged["raw"] = raw_all
    return merged


def _atomic_write(path: str, lines: list[str]) -> None:
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp = os.path.join(directory, f".setting.txt.{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.writelines(lines)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def save(path: str, updates: dict[str, str]) -> None:
    """Update only given keys; keep all other lines/comments; atomic write."""
    existing: list[str] = []
    if os.path.isfile(path):
        try:
            existing = _read_file(path)
        except OSError:
            existing = []
    remaining = {k.lower(): str(v) for k, v in updates.items()}
    out_lines: list[str] = []
    for raw in existing:
        m = _KV.match(raw)
        if m and m.group(1).lower() in remaining:
            key = m.group(1).lower()
            if key in remaining:
                eol = "\r\n" if raw.endswith("\r\n") else ("\n" if raw.endswith("\n") else "\n")
                out_lines.append(f"{m.group(1).strip()}={remaining.pop(key)}{eol}")
                continue
        out_lines.append(raw)
    for k, v in remaining.items():
        out_lines.append(f"{k}={v}\n")
    _atomic_write(path, out_lines)


def effective_port(paths: list[str]) -> int:
    """Environment override wins; otherwise setting.txt; otherwise 8080."""
    env = os.environ.get("INDEX_TRANSLATE_PORT", "").strip()
    if env:
        p = valid_port(env)
        if p is not None:
            return p
    try:
        return int(load(paths)["port"])
    except Exception:
        return DEFAULT_PORT
