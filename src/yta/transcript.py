"""Transcript track selection and fetching.

Fallback chain (per README): manual subs -> auto-generated subs -> auto-translated.
Default language is the video's original language; --lang overrides.
"""

from __future__ import annotations

from . import cache, engine
from .errors import BlockedError, NoTranscriptError


def _pick_vtt_url(formats: list[dict]) -> str | None:
    for f in formats:
        if f.get("ext") == "vtt" and f.get("url"):
            return f["url"]
    return None


def _original_lang(info: dict, autos: dict) -> str | None:
    lang = info.get("language")
    if lang:
        return lang.split("-")[0]
    for key in autos:
        if key.endswith("-orig"):
            return key[: -len("-orig")].split("-")[0]
    return None


def resolve_track(info: dict, lang: str | None) -> tuple[str, str, str]:
    """Return (resolved_lang, kind, vtt_url).

    kind is one of: manual, auto, auto-translated.
    """
    subs: dict = info.get("subtitles") or {}
    autos: dict = info.get("automatic_captions") or {}
    original = _original_lang(info, autos)
    target = lang or original

    if target is None and subs:
        target = next(iter(subs))

    candidates: list[tuple[str, str, list[dict]]] = []
    if target:
        # manual subs: exact match, then regional variants (e.g. en -> en-US)
        if target in subs:
            candidates.append((target, "manual", subs[target]))
        else:
            for key, fmts in subs.items():
                if key.split("-")[0] == target:
                    candidates.append((key, "manual", fmts))
                    break
        # auto-generated original track
        if f"{target}-orig" in autos:
            candidates.append((target, "auto", autos[f"{target}-orig"]))
        # plain auto track: original if it matches the video language, else a translation
        if target in autos:
            kind = "auto" if target == original else "auto-translated"
            candidates.append((target, kind, autos[target]))

    for resolved, kind, fmts in candidates:
        url = _pick_vtt_url(fmts)
        if url:
            return resolved, kind, url

    available = sorted(subs.keys())
    orig_keys = sorted(k for k in autos if k.endswith("-orig"))
    detail = []
    if available:
        detail.append(f"manual: {', '.join(available[:10])}")
    if orig_keys:
        detail.append(f"auto: {', '.join(orig_keys)}")
    if not subs and not autos:
        raise NoTranscriptError(
            "no subtitles exist for this video (none manual, none auto-generated)",
            hint="skip this video or rely on metadata/comments",
        )
    raise NoTranscriptError(
        f"no transcript found for language '{target}'"
        + (f" [{'; '.join(detail)}]" if detail else ""),
        hint="retry with --lang <code> from the listed languages",
    )


def get_transcript(url: str, lang: str | None, refresh: bool = False) -> dict:
    """Fetch (or read from cache) a transcript. Returns
    {"id", "title", "lang", "kind", "vtt"}."""
    vid = engine.video_key(url)
    cache_rel = f"video/{vid}/transcript_{lang or 'default'}.json"
    if not refresh:
        cached = cache.get_json(cache_rel, cache.TTL_TRANSCRIPT)
        if cached:
            return cached

    info = engine.extract(url)
    resolved, kind, vtt_url = resolve_track(info, lang)
    try:
        vtt_text = engine.fetch_url(vtt_url)
    except BlockedError as e:
        if kind == "auto-translated":
            # YouTube heavily rate-limits translated tracks for anonymous access
            raise BlockedError(
                f"YouTube blocked the auto-translated '{resolved}' track",
                hint="translated tracks are usually blocked anonymously; "
                "fetch the original language (omit --lang) and translate yourself",
            ) from e
        raise
    result = {
        "id": info.get("id", vid),
        "title": info.get("title"),
        "lang": resolved,
        "kind": kind,
        "vtt": vtt_text,
    }
    cache.put_json(cache_rel, result)
    return result
