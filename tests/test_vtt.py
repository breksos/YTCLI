"""Tests for VTT parsing and deduplication (yta.vtt)."""

from yta import vtt

# A realistic slice of YouTube auto-generated VTT: rolling cues where each
# line reappears as the first line of the following cue, plus inline
# word-level timestamp/color tags.
AUTO_VTT = """WEBVTT
Kind: captions
Language: tr

00:00:00.320 --> 00:00:02.879 align:start position:0%

Hepinize<00:00:00.719><c> merhaba</c><00:00:01.520><c> arkadaşlar</c>

00:00:02.879 --> 00:00:04.720 align:start position:0%
Hepinize merhaba arkadaşlar
Gülersen<00:00:03.360><c> kaybedersin</c>

00:00:04.720 --> 00:00:06.640 align:start position:0%
Gülersen kaybedersin
Gerçek<00:00:05.200><c> hayata</c><00:00:05.680><c> hoş</c><00:00:06.000><c> geldiniz</c>
"""

MANUAL_VTT = """WEBVTT

1
00:00:01.000 --> 00:00:03.000
First line here

2
00:01:05.500 --> 00:01:07.000
Second &amp; final line
"""


def test_auto_vtt_dedupes_rolling_lines():
    lines = vtt.extract_lines(AUTO_VTT)
    texts = [l.text for l in lines]
    assert texts == [
        "Hepinize merhaba arkadaşlar",
        "Gülersen kaybedersin",
        "Gerçek hayata hoş geldiniz",
    ]


def test_inline_tags_stripped():
    lines = vtt.extract_lines(AUTO_VTT)
    for l in lines:
        assert "<" not in l.text and ">" not in l.text


def test_start_times_parsed():
    lines = vtt.extract_lines(AUTO_VTT)
    assert lines[0].start == 0.32
    assert lines[1].start == 2.879


def test_manual_vtt_cue_numbers_and_entities():
    lines = vtt.extract_lines(MANUAL_VTT)
    assert [l.text for l in lines] == ["First line here", "Second & final line"]
    assert lines[1].start == 65.5


def test_empty_and_header_only_input():
    assert vtt.extract_lines("") == []
    assert vtt.extract_lines("WEBVTT\nKind: captions\nLanguage: tr\n") == []


def test_to_text_plain_and_timestamps():
    lines = vtt.extract_lines(MANUAL_VTT)
    assert vtt.to_text(lines) == "First line here\nSecond & final line"
    stamped = vtt.to_text(lines, timestamps=True)
    assert stamped.splitlines() == [
        "[00:01] First line here",
        "[01:05] Second & final line",
    ]


def test_timestamp_format_over_an_hour():
    assert vtt._fmt_ts(3725) == "1:02:05"
    assert vtt._fmt_ts(59) == "00:59"


def test_duplicate_far_apart_is_kept():
    # Dedup window is small on purpose: a line legitimately repeated later
    # in the video (outside the rolling window) must be kept.
    vtt_text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nhello\n\n" + (
        "00:00:03.000 --> 00:00:04.000\na\n\n"
        "00:00:05.000 --> 00:00:06.000\nb\n\n"
        "00:00:07.000 --> 00:00:08.000\nc\n\n"
        "00:00:09.000 --> 00:00:10.000\nhello\n"
    )
    texts = [l.text for l in vtt.extract_lines(vtt_text)]
    assert texts == ["hello", "a", "b", "c", "hello"]
