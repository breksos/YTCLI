"""Flat-file disk cache under ~/.yta/cache/, keyed by video ID where possible.

Layout:
    ~/.yta/cache/video/<id>/meta.json
    ~/.yta/cache/video/<id>/transcript_<lang>.json
    ~/.yta/cache/video/<id>/comments_<sort>_<limit>.json
    ~/.yta/cache/search/<hash>.json
    ~/.yta/cache/channel/<hash>.json
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path

CACHE_DIR = Path.home() / ".yta" / "cache"

# TTLs in seconds; None = never expires
TTL_META = 24 * 3600
TTL_TRANSCRIPT = None  # transcripts don't change
TTL_COMMENTS = 24 * 3600
TTL_SEARCH = 6 * 3600
TTL_CHANNEL = 6 * 3600


def key_hash(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]


def get_json(rel: str, ttl: float | None):
    path = CACHE_DIR / rel
    if not path.exists():
        return None
    if ttl is not None and time.time() - path.stat().st_mtime > ttl:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def put_json(rel: str, data) -> None:
    path = CACHE_DIR / rel
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass  # cache failures must never break a fetch


def clear() -> None:
    shutil.rmtree(CACHE_DIR, ignore_errors=True)


def stats() -> tuple[int, int]:
    """Return (file_count, total_bytes)."""
    count = size = 0
    if CACHE_DIR.exists():
        for p in CACHE_DIR.rglob("*"):
            if p.is_file():
                count += 1
                size += p.stat().st_size
    return count, size
