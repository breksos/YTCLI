# yta — YouTube data fetcher for agents

`yta` fetches YouTube transcripts, search results, metadata, comments, and channel
listings as grep-able plain text or JSON. It is the "hands" of this project; you
(the agent) are the analyzer.

## Setup

The CLI lives in this repo (`src/yta/`); the environment is managed by uv:

```
uv run yta <command> ...                   # preferred; syncs env automatically
.venv\Scripts\yta.exe <command> ...        # direct call also works (Windows)
```

If the env doesn't exist yet: `uv sync` (installs deps + the CLI from uv.lock).
Run tests with `uv run pytest`.

## Commands

| Command | Purpose |
|---|---|
| `yta transcript <url\|id> [-l tr] [-t] [-o f.txt]` | Transcript, deduplicated, one line per cue. Defaults to the video's original language. `-t` adds `[MM:SS]` timestamps. |
| `yta search "<query>" -n 20 [--full]` | Search results: `N. title \| channel \| views \| duration \| date \| url` per line. |
| `yta meta <url\|id>` | `key: value` lines — title, channel, upload_date, views, likes, tags, description. |
| `yta comments <url\|id> -n 200 [--sort top\|new]` | One comment per line: `[likes] author (date): text`. Replies prefixed `> `. |
| `yta channel <url\|@handle\|handle> -n 50 [--full]` | Channel's recent videos, newest first, same line format as search. |
| `yta cache info` / `yta cache clear` | Inspect / wipe the disk cache. |

All commands accept `--json` (structured output), `-o FILE` (write to file),
and `--refresh` (bypass cache). Bare 11-char video IDs work anywhere a URL does.

## Intended workflow

1. `yta search "topic" -n 20` or `yta channel <url> -n 50` to find candidates.
2. `yta meta <url>` to check title, date, views before committing.
3. `yta transcript <url> -o transcript.txt` — **always `-o` for transcripts and
   comments**, then `grep -n "keyword" transcript.txt`. Dumping to stdout burns
   your context window.
4. `yta comments <url> -n 200 -o comments.txt`, then grep.

## Errors and how to react

Errors are one line on stderr: `error[<code>]: <message> (hint: ...)`.

| Exit | Code | Reaction |
|---|---|---|
| 2 | `usage` | Fix the argument (bad URL/flag). |
| 3 | `video-unavailable` | Private/removed/members-only. Skip the video. |
| 4 | `age-restricted` | Needs sign-in; this CLI is anonymous by design. Skip. |
| 5 | `no-transcript` | No subs for that language. The message lists available languages — retry with `--lang`, or fall back to metadata/comments. |
| 6 | `blocked` | Rate-limited by YouTube. Wait a few minutes; cached data still works. If it was an auto-translated track, fetch the original language instead and translate yourself. |
| 7 | `network` | Connectivity problem. Retry. |
| 1 | `unexpected` | Unclassified; read the message. |

## Gotchas

- **Flat vs full listings.** `search` and `channel` are fast/flat by default:
  `upload_date` is `-`/`null` and view counts are rounded (~3 significant
  figures, so the same video can show `125000` here and `125396` in `meta`).
  Add `--full` (one extra request per result) or run `yta meta` on the URLs
  you care about. For "what is the newest video?" use `yta channel <url> -n 5
  --full` — one command, exact dates.
- **Channel ordering is reliable.** `yta channel` lists uploads strictly
  newest-first even in flat mode; you can trust position 1 is the latest
  upload without verifying via `meta`.
- **Localized titles.** Flat search returns titles auto-translated to the request
  locale (often English). `--full` and `yta meta` return the original title.
- **Auto-translated transcripts are usually blocked** for anonymous access
  (exit 6). Fetch the original language (just omit `--lang`) and translate the
  text yourself.
- **Auto captions include non-speech noise.** When the stderr summary says
  `kind=auto`, expect captioned music/outro lyrics (sometimes in another
  language) mixed into the transcript tail — don't mistake grep hits there
  for spoken content.
- **Guessed @handles can be wrong.** Popular names are often squatted or empty
  (0 videos triggers a stderr note). Find the real channel via
  `yta search "creator name"` → `yta meta <video>` → `channel_url`.
- **Cache** lives at `~/.yta/cache` (transcripts forever; meta/comments 24h;
  search/channel 6h). Re-running commands is cheap — don't hesitate to re-grep
  from a fresh fetch with `--refresh` only when staleness matters.
- Transcript/comments commands print a one-line summary to **stderr**
  (e.g. `transcript: lang=tr kind=auto lines=783`) — that's diagnostics, not data.
