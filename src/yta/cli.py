"""yta command-line interface (Typer app).

Output contract:
- Default output is grep-able plain text; --json gives stable structured output.
- -o FILE writes the payload to a file and prints a one-line confirmation.
- Errors are a single parseable line on stderr with a meaningful exit code
  (see yta.errors for the taxonomy); stdout stays clean.
"""

from __future__ import annotations

import datetime as _dt
import functools
import json
import sys
from pathlib import Path
from typing import Optional

import typer

from . import __version__, cache, engine, vtt
from . import transcript as transcript_mod
from .errors import UsageError, YtaError, print_error

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    context_settings={"help_option_names": ["-h", "--help"]},
    help=(
        "YouTube data fetcher for agents: transcripts, search, metadata, "
        "comments, channel listings.\n\n"
        "Default output is grep-able plain text; add --json for structured output. "
        "Use -o FILE to write results to a file instead of stdout (recommended for "
        "transcripts and comments, then grep the file). Errors are one parseable "
        "line on stderr: error[<code>]: <message> (hint: ...), with distinct exit "
        "codes: 2 usage, 3 unavailable, 4 age-restricted, 5 no transcript, "
        "6 blocked/rate-limited, 7 network. Results are cached under ~/.yta/cache; "
        "use --refresh to force a refetch."
    ),
)

cache_app = typer.Typer(help="Inspect or clear the disk cache (~/.yta/cache).")
app.add_typer(cache_app, name="cache")


def _guard(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except YtaError as e:
            print_error(e)
            raise typer.Exit(e.exit_code)
        except (typer.Exit, typer.Abort, KeyboardInterrupt):
            raise
        except Exception as e:  # anything unclassified: still one line, exit 1
            err = YtaError(f"{type(e).__name__}: {e}")
            print_error(err)
            raise typer.Exit(1)

    return wrapper


def _emit(text: str, out: Optional[Path]) -> None:
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
        lines = text.count("\n") + 1
        print(f"wrote {out} ({lines} lines, {len(text)} chars)")
    else:
        print(text)


def _emit_json(data, out: Optional[Path]) -> None:
    _emit(json.dumps(data, ensure_ascii=False, indent=2), out)


def _date(upload_date: Optional[str]) -> Optional[str]:
    if upload_date and len(upload_date) == 8:
        return f"{upload_date[:4]}-{upload_date[4:6]}-{upload_date[6:]}"
    return upload_date


def _duration(seconds) -> str:
    if not isinstance(seconds, (int, float)):
        return "-"
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def _get_meta(url: str, refresh: bool) -> dict:
    """Full video metadata, slimmed to a stable schema, cached 24h."""
    vid = engine.video_key(url)
    rel = f"video/{vid}/meta.json"
    if not refresh:
        cached = cache.get_json(rel, cache.TTL_META)
        if cached:
            return cached
    info = engine.extract(url)
    slim = {
        "id": info.get("id"),
        "title": info.get("title"),
        "channel": info.get("channel") or info.get("uploader"),
        "channel_id": info.get("channel_id"),
        "channel_url": info.get("channel_url") or info.get("uploader_url"),
        "upload_date": _date(info.get("upload_date")),
        "duration": info.get("duration"),
        "view_count": info.get("view_count"),
        "like_count": info.get("like_count"),
        "comment_count": info.get("comment_count"),
        "language": info.get("language"),
        "url": info.get("webpage_url"),
        "tags": info.get("tags") or [],
        "description": info.get("description") or "",
    }
    cache.put_json(rel, slim)
    return slim


def _flat_entry(e: dict, fallback_channel: str | None = None) -> dict:
    return {
        "id": e.get("id"),
        "title": e.get("title"),
        "channel": e.get("channel") or e.get("uploader") or fallback_channel,
        "duration": e.get("duration"),
        "view_count": e.get("view_count"),
        "upload_date": None,  # not provided by flat extraction; use --full or `yta meta`
        "url": e.get("url") or e.get("webpage_url") or f"https://www.youtube.com/watch?v={e.get('id')}",
    }


def _enrich_entries(entries: list[dict], refresh: bool) -> list[dict]:
    enriched = []
    for e in entries:
        meta = _get_meta(e["url"], refresh)
        enriched.append(
            {
                "id": meta["id"],
                "title": meta["title"],
                "channel": meta["channel"],
                "duration": meta["duration"],
                "view_count": meta["view_count"],
                "upload_date": meta["upload_date"],
                "url": meta["url"],
            }
        )
    return enriched


def _listing_text(entries: list[dict]) -> str:
    lines = []
    for i, e in enumerate(entries, 1):
        views = e["view_count"] if e["view_count"] is not None else "-"
        lines.append(
            f"{i}. {e['title']} | {e['channel'] or '-'} | {views} views"
            f" | {_duration(e['duration'])} | {e['upload_date'] or '-'} | {e['url']}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------- transcript


@app.command()
@_guard
def transcript(
    url: str = typer.Argument(..., help="Video URL or 11-char video ID."),
    lang: Optional[str] = typer.Option(
        None,
        "--lang",
        "-l",
        help="Language code (e.g. tr, en). Default: the video's original language. "
        "Fallback chain: manual subs -> auto-generated -> auto-translated.",
    ),
    timestamps: bool = typer.Option(
        False, "--timestamps", "-t", help="Prefix each line with [MM:SS] start time."
    ),
    json_mode: bool = typer.Option(False, "--json", help="Structured JSON output."),
    out: Optional[Path] = typer.Option(
        None, "-o", "--output", help="Write to file instead of stdout (recommended, then grep)."
    ),
    refresh: bool = typer.Option(False, "--refresh", help="Bypass cache and refetch."),
):
    """Fetch a video transcript as clean, deduplicated text (one line per cue)."""
    video_url = engine.normalize_video_url(url)
    result = transcript_mod.get_transcript(video_url, lang, refresh)
    lines = vtt.extract_lines(result["vtt"])
    if json_mode:
        _emit_json(
            {
                "id": result["id"],
                "title": result["title"],
                "lang": result["lang"],
                "kind": result["kind"],
                "lines": [{"start": round(l.start, 2), "text": l.text} for l in lines],
            },
            out,
        )
    else:
        _emit(vtt.to_text(lines, timestamps), out)
        print(f"transcript: lang={result['lang']} kind={result['kind']} lines={len(lines)}", file=sys.stderr)


# ---------------------------------------------------------------- search


@app.command()
@_guard
def search(
    query: str = typer.Argument(..., help="Search query."),
    limit: int = typer.Option(10, "-n", "--limit", min=1, max=100, help="Number of results."),
    full: bool = typer.Option(
        False,
        "--full",
        help="Fetch full metadata per result (adds upload_date and exact views; "
        "one extra request per result, so slower).",
    ),
    json_mode: bool = typer.Option(False, "--json", help="Structured JSON output."),
    out: Optional[Path] = typer.Option(None, "-o", "--output", help="Write to file instead of stdout."),
    refresh: bool = typer.Option(False, "--refresh", help="Bypass cache and refetch."),
):
    """Search YouTube. Fast flat results by default (upload date missing; use --full or `yta meta`)."""
    rel = f"search/{cache.key_hash(query, str(limit))}.json"
    entries = None if refresh else cache.get_json(rel, cache.TTL_SEARCH)
    if entries is None:
        info = engine.extract(f"ytsearch{limit}:{query}", flat=True)
        entries = [_flat_entry(e) for e in info.get("entries") or []]
        cache.put_json(rel, entries)
    if full:
        entries = _enrich_entries(entries, refresh)
    if json_mode:
        _emit_json(entries, out)
    else:
        _emit(_listing_text(entries) or "(no results)", out)


# ---------------------------------------------------------------- meta


@app.command()
@_guard
def meta(
    url: str = typer.Argument(..., help="Video URL or 11-char video ID."),
    json_mode: bool = typer.Option(False, "--json", help="Structured JSON output."),
    out: Optional[Path] = typer.Option(None, "-o", "--output", help="Write to file instead of stdout."),
    refresh: bool = typer.Option(False, "--refresh", help="Bypass cache and refetch."),
):
    """Video metadata: title, channel, upload date, duration, views, likes."""
    video_url = engine.normalize_video_url(url)
    m = _get_meta(video_url, refresh)
    if json_mode:
        _emit_json(m, out)
        return
    lines = []
    for key in (
        "id",
        "title",
        "channel",
        "channel_url",
        "upload_date",
        "view_count",
        "like_count",
        "comment_count",
        "language",
        "url",
    ):
        if m.get(key) is not None:
            lines.append(f"{key}: {m[key]}")
    lines.append(f"duration: {_duration(m.get('duration'))}")
    if m.get("tags"):
        lines.append(f"tags: {', '.join(m['tags'])}")
    desc = " ".join((m.get("description") or "").split())
    if desc:
        lines.append(f"description: {desc}")
    _emit("\n".join(lines), out)


# ---------------------------------------------------------------- comments


@app.command()
@_guard
def comments(
    url: str = typer.Argument(..., help="Video URL or 11-char video ID."),
    limit: int = typer.Option(100, "--limit", "-n", min=1, help="Max comments to fetch."),
    sort: str = typer.Option("top", "--sort", help="Sort order: 'top' or 'new'."),
    json_mode: bool = typer.Option(False, "--json", help="Structured JSON output."),
    out: Optional[Path] = typer.Option(
        None, "-o", "--output", help="Write to file instead of stdout (recommended, then grep)."
    ),
    refresh: bool = typer.Option(False, "--refresh", help="Bypass cache and refetch."),
):
    """Fetch comments: one line each with likes, author, date, text. Replies are marked with '>'."""
    if sort not in ("top", "new"):
        raise UsageError("--sort must be 'top' or 'new'")
    video_url = engine.normalize_video_url(url)
    vid = engine.video_key(video_url)
    rel = f"video/{vid}/comments_{sort}_{limit}.json"
    items = None if refresh else cache.get_json(rel, cache.TTL_COMMENTS)
    if items is None:
        info = engine.extract(video_url, comments_limit=limit, comment_sort=sort)
        items = []
        for c in info.get("comments") or []:
            ts = c.get("timestamp")
            date = (
                _dt.datetime.fromtimestamp(ts, tz=_dt.timezone.utc).strftime("%Y-%m-%d")
                if isinstance(ts, (int, float))
                else None
            )
            items.append(
                {
                    "author": c.get("author"),
                    "text": c.get("text") or "",
                    "like_count": c.get("like_count") or 0,
                    "date": date,
                    "is_reply": c.get("parent") not in (None, "root"),
                }
            )
        cache.put_json(rel, items)
    if json_mode:
        _emit_json(items, out)
        return
    lines = []
    for c in items:
        flat_text = " ".join(c["text"].split())
        prefix = "> " if c["is_reply"] else ""
        lines.append(f"{prefix}[{c['like_count']} likes] {c['author']} ({c['date'] or '-'}): {flat_text}")
    _emit("\n".join(lines) or "(no comments)", out)
    print(f"comments: fetched={len(items)} sort={sort}", file=sys.stderr)


# ---------------------------------------------------------------- channel


@app.command()
@_guard
def channel(
    url: str = typer.Argument(..., help="Channel URL, @handle, or bare handle (e.g. enesbatur)."),
    limit: int = typer.Option(30, "--limit", "-n", min=1, max=200, help="Max videos to list."),
    full: bool = typer.Option(
        False,
        "--full",
        help="Fetch full metadata per video (adds upload_date and exact views; slower).",
    ),
    json_mode: bool = typer.Option(False, "--json", help="Structured JSON output."),
    out: Optional[Path] = typer.Option(None, "-o", "--output", help="Write to file instead of stdout."),
    refresh: bool = typer.Option(False, "--refresh", help="Bypass cache and refetch."),
):
    """List a channel's recent videos (newest first). Flat by default; upload dates need --full."""
    channel_url = engine.normalize_channel_url(url)
    rel = f"channel/{cache.key_hash(channel_url, str(limit))}.json"
    entries = None if refresh else cache.get_json(rel, cache.TTL_CHANNEL)
    if entries is None:
        try:
            info = engine.extract(channel_url, flat=True, playlist_end=limit)
        except YtaError as e:
            # some channels have no /videos tab (e.g. shorts-only); retry the root
            if "videos tab" in e.message and channel_url.endswith("/videos"):
                info = engine.extract(channel_url[: -len("/videos")], flat=True, playlist_end=limit)
            else:
                raise
        channel_name = info.get("channel") or info.get("uploader") or info.get("title")
        entries = [_flat_entry(e, channel_name) for e in (info.get("entries") or [])[:limit]]
        cache.put_json(rel, entries)
    if not entries:
        print(
            "note: channel exists but has 0 videos; a guessed @handle may point to the "
            "wrong channel. Search the creator with `yta search` and use the channel_url "
            "from `yta meta` on one of their videos.",
            file=sys.stderr,
        )
    if full:
        entries = _enrich_entries(entries, refresh)
    if json_mode:
        _emit_json(entries, out)
    else:
        _emit(_listing_text(entries) or "(no videos)", out)


# ---------------------------------------------------------------- cache


@cache_app.command("info")
@_guard
def cache_info():
    """Show cache location, file count, and size."""
    count, size = cache.stats()
    print(f"path: {cache.CACHE_DIR}")
    print(f"files: {count}")
    print(f"size: {size / 1024 / 1024:.1f} MB")


@cache_app.command("clear")
@_guard
def cache_clear():
    """Delete the entire cache."""
    count, size = cache.stats()
    cache.clear()
    print(f"cleared {count} files ({size / 1024 / 1024:.1f} MB)")


# ---------------------------------------------------------------- entry point


def _version_callback(value: bool):
    if value:
        print(f"yta {__version__}")
        raise typer.Exit()


@app.callback()
def _main_callback(
    version: bool = typer.Option(
        False, "--version", "-V", callback=_version_callback, is_eager=True, help="Show version."
    ),
):
    pass


def main():
    # Windows consoles may default to a legacy codepage; transcripts are UTF-8.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass
    app()


if __name__ == "__main__":
    main()
