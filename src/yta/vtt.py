"""VTT parsing and deduplication.

YouTube auto-generated subtitles roll lines across cues: each line typically
appears twice (as the second line of one cue and the first line of the next),
plus inline word-level timestamp tags. Raw VTT is ~60% duplicated; this module
reduces it to clean, one-line-per-cue text.
"""

from __future__ import annotations

import html
import re
from collections import deque
from dataclasses import dataclass

_TAG = re.compile(r"<[^>]*>")
_TIME = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[.,](\d{3})")
_WS = re.compile(r"\s+")
_HEADER_PREFIXES = ("WEBVTT", "Kind:", "Language:", "NOTE", "STYLE", "REGION")


@dataclass
class Line:
    start: float  # seconds
    text: str


def extract_lines(vtt: str) -> list[Line]:
    out: list[Line] = []
    recent: deque[str] = deque(maxlen=3)  # rolling-dedup window
    start = 0.0
    for raw in vtt.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith(_HEADER_PREFIXES):
            continue
        if "-->" in stripped:
            m = _TIME.search(stripped)
            if m:
                h, mn, s, ms = (int(g) for g in m.groups())
                start = h * 3600 + mn * 60 + s + ms / 1000
            continue
        if stripped.isdigit():  # cue sequence numbers
            continue
        text = _WS.sub(" ", html.unescape(_TAG.sub("", stripped))).strip()
        if not text or text in recent:
            continue
        recent.append(text)
        out.append(Line(start, text))
    return out


def _fmt_ts(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{sec:02d}"
    return f"{m:02d}:{sec:02d}"


def to_text(lines: list[Line], timestamps: bool = False) -> str:
    if timestamps:
        return "\n".join(f"[{_fmt_ts(l.start)}] {l.text}" for l in lines)
    return "\n".join(l.text for l in lines)
