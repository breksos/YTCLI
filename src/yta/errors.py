"""Error taxonomy: distinct, one-line, parseable errors with meaningful exit codes.

Exit codes:
    0  success
    1  unexpected/unclassified error
    2  usage error (bad arguments, unsupported URL)
    3  video unavailable (private, removed, does not exist, members-only)
    4  age-restricted (requires sign-in; this CLI is anonymous by design)
    5  no transcript (no subtitles in the requested language, or disabled)
    6  blocked / rate-limited by YouTube
    7  network error (DNS, timeout, connection)

Errors are printed to stderr as a single line:
    error[<code-name>]: <message> (hint: <what the agent should do>)
"""

from __future__ import annotations

import re
import sys


class YtaError(Exception):
    code = "unexpected"
    exit_code = 1

    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.message = message
        self.hint = hint


class UsageError(YtaError):
    code = "usage"
    exit_code = 2


class UnavailableError(YtaError):
    code = "video-unavailable"
    exit_code = 3


class AgeRestrictedError(YtaError):
    code = "age-restricted"
    exit_code = 4


class NoTranscriptError(YtaError):
    code = "no-transcript"
    exit_code = 5


class BlockedError(YtaError):
    code = "blocked"
    exit_code = 6


class NetworkError(YtaError):
    code = "network"
    exit_code = 7


def print_error(err: YtaError) -> None:
    line = f"error[{err.code}]: {err.message}"
    if err.hint:
        line += f" (hint: {err.hint})"
    print(line, file=sys.stderr)


_FIRST_LINE = re.compile(r"^ERROR:\s*", re.IGNORECASE)


def classify(raw: str) -> YtaError:
    """Map a raw yt-dlp/network error message onto the taxonomy."""
    msg = raw.strip().splitlines()[0] if raw.strip() else "unknown error"
    msg = _FIRST_LINE.sub("", msg)
    low = raw.lower()

    if "not a bot" in low or "429" in low or "too many requests" in low:
        return BlockedError(
            "YouTube is rate-limiting or blocking this IP",
            hint="wait a few minutes and retry; cached results still work",
        )
    if "confirm your age" in low or "age-restricted" in low or "age restricted" in low:
        return AgeRestrictedError(
            "video is age-restricted and requires sign-in",
            hint="not retrievable anonymously; skip this video",
        )
    if "private video" in low or "video is private" in low:
        return UnavailableError("video is private", hint="skip this video")
    if "members-only" in low or "join this channel" in low:
        return UnavailableError("video is members-only", hint="skip this video")
    if (
        "video unavailable" in low
        or "no longer available" in low
        or "has been removed" in low
        or "account associated with this video has been terminated" in low
        or "does not exist" in low
    ):
        return UnavailableError("video is unavailable (removed or does not exist)", hint="skip this video")
    if "unsupported url" in low or "is not a valid url" in low or "invalid url" in low:
        return UsageError("not a valid or supported YouTube URL", hint="pass a watch/shorts/channel URL or a video ID")
    if (
        "getaddrinfo failed" in low
        or "timed out" in low
        or "timeout" in low
        or "connection refused" in low
        or "connection reset" in low
        or "network is unreachable" in low
        or "unable to download webpage" in low
    ):
        return NetworkError("network error while contacting YouTube", hint="check connectivity and retry")

    return YtaError(msg)
