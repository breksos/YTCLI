"""Tests for the error taxonomy and classifier (yta.errors)."""

import pytest

from yta import errors
from yta.errors import (
    AgeRestrictedError,
    BlockedError,
    NetworkError,
    UnavailableError,
    UsageError,
    YtaError,
    classify,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        # blocked / rate limited
        ("ERROR: Sign in to confirm you're not a bot. Use --cookies ...", BlockedError),
        ("HTTP Error 429: Too Many Requests", BlockedError),
        # age restriction
        ("ERROR: Sign in to confirm your age. This video may be inappropriate.", AgeRestrictedError),
        # unavailable variants
        ("ERROR: Private video. Sign in if you've been granted access.", UnavailableError),
        ("ERROR: [youtube] abc: Video unavailable", UnavailableError),
        ("ERROR: This video has been removed by the uploader", UnavailableError),
        ("ERROR: Join this channel to get access to members-only content", UnavailableError),
        ("The account associated with this video has been terminated", UnavailableError),
        # usage
        ("ERROR: Unsupported URL: https://example.com/foo", UsageError),
        ("'watch?v' is not a valid URL", UsageError),
        # network
        ("<urlopen error [Errno 11001] getaddrinfo failed>", NetworkError),
        ("ERROR: Unable to download webpage: The read operation timed out", NetworkError),
        ("Connection reset by peer", NetworkError),
    ],
)
def test_classify_taxonomy(raw, expected):
    err = classify(raw)
    assert type(err) is expected


def test_classify_unknown_falls_back_to_generic():
    err = classify("ERROR: something completely novel happened")
    assert type(err) is YtaError
    assert err.exit_code == 1
    assert err.code == "unexpected"
    # the ERROR: prefix is stripped and only the first line kept
    assert err.message == "something completely novel happened"


def test_classify_keeps_first_line_only():
    err = classify("ERROR: novel failure\nTraceback (most recent call last):\n  ...")
    assert "\n" not in err.message


def test_exit_codes_are_distinct_and_stable():
    codes = {
        UsageError: 2,
        UnavailableError: 3,
        AgeRestrictedError: 4,
        errors.NoTranscriptError: 5,
        BlockedError: 6,
        NetworkError: 7,
    }
    for cls, exit_code in codes.items():
        assert cls.exit_code == exit_code
    names = [cls.code for cls in codes]
    assert len(set(names)) == len(names)


def test_print_error_single_parseable_line(capsys):
    errors.print_error(BlockedError("rate limited", hint="wait and retry"))
    captured = capsys.readouterr()
    assert captured.out == ""  # errors never pollute stdout
    assert captured.err == "error[blocked]: rate limited (hint: wait and retry)\n"


def test_print_error_without_hint(capsys):
    errors.print_error(YtaError("boom"))
    assert capsys.readouterr().err == "error[unexpected]: boom\n"
