"""Thin wrapper around yt-dlp in library mode. All network I/O goes through here."""

from __future__ import annotations

import re

import yt_dlp
from yt_dlp.utils import DownloadError, ExtractorError

from .errors import UsageError, YtaError, classify


class _SilentLogger:
    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        pass


def _base_opts() -> dict:
    return {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noprogress": True,
        "logger": _SilentLogger(),
        "socket_timeout": 20,
        "retries": 2,
        "color": {"stdout": "never", "stderr": "never"},
    }


def extract(
    url: str,
    *,
    flat: bool = False,
    playlist_end: int | None = None,
    comments_limit: int | None = None,
    comment_sort: str = "top",
) -> dict:
    """Run yt-dlp extract_info and return sanitized (JSON-safe) info."""
    opts = _base_opts()
    if flat:
        opts["extract_flat"] = "in_playlist"
    if playlist_end is not None:
        opts["playlistend"] = playlist_end
    if comments_limit is not None:
        opts["getcomments"] = True
        opts["extractor_args"] = {
            "youtube": {
                "max_comments": [str(comments_limit)],
                "comment_sort": [comment_sort],
            }
        }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info is None:
                raise YtaError("yt-dlp returned no data for this URL")
            return ydl.sanitize_info(info)
    except (DownloadError, ExtractorError) as e:
        raise classify(str(e)) from e


def fetch_url(url: str) -> str:
    """Download a raw resource (e.g. a subtitle VTT file) as text."""
    try:
        with yt_dlp.YoutubeDL(_base_opts()) as ydl:
            return ydl.urlopen(url).read().decode("utf-8", "replace")
    except Exception as e:  # urllib/yt-dlp raise a variety of transport errors here
        raise classify(str(e)) from e


_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_URL_ID = re.compile(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([A-Za-z0-9_-]{11})")


def video_key(url: str) -> str:
    """Stable cache key for a video URL: the 11-char video ID, or a hash fallback."""
    if _VIDEO_ID.match(url):
        return url
    m = _URL_ID.search(url)
    if m:
        return m.group(1)
    from . import cache

    return cache.key_hash(url)


def normalize_video_url(arg: str) -> str:
    """Accept a full URL or a bare 11-char video ID."""
    if _VIDEO_ID.match(arg):
        return f"https://www.youtube.com/watch?v={arg}"
    if arg.startswith(("http://", "https://")):
        return arg
    raise UsageError(
        f"'{arg}' is not a YouTube URL or video ID",
        hint="pass a full URL or an 11-character video ID",
    )


_CHANNEL_TABS = ("/videos", "/shorts", "/streams", "/playlists")


def normalize_channel_url(arg: str) -> str:
    """Accept a channel URL, @handle, or bare handle; target the /videos tab."""
    a = arg.strip().rstrip("/")
    if a.startswith(("http://", "https://")):
        if not a.endswith(_CHANNEL_TABS):
            a += "/videos"
        return a
    if not a.startswith("@"):
        a = "@" + a
    return f"https://www.youtube.com/{a}/videos"
