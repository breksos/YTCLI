# YTCLI

A YouTube data-fetching CLI (`yta`) built to be operated by AI agents. This repo is the CLI only — the agent harness that drives it to answer research questions lives in a separate project.

## The Idea

LLM agents are good at analyzing text but bad at getting it. This project splits the problem cleanly in two:

1. **`yta` — the CLI (Part 1).** A standalone, agent-agnostic command-line tool that fetches YouTube data — transcripts, search results, metadata, comments, channel listings — and outputs it as grep-able plain text or structured JSON. It knows nothing about LLMs.
2. **The harness (Part 2).** A specialized agent that uses the CLI as its hands. Conceptually: `ScraperHarness(prompt: str) -> list[(text, url, date)]`. A prompt goes in; the agent decides which CLI commands to run, dumps outputs to files, greps and reads them, and returns structured findings.

The quality of Part 1 determines the difficulty of Part 2. If the CLI has good `--help` text, predictable output, and parseable errors, the harness is almost trivial.

A typical agent workflow the design serves:

```
yta search "enesbatur" -n 20          # find candidate videos
yta meta <url>                        # check title, date, views
yta transcript <url> -o transcript.txt
grep -n "keyword" transcript.txt      # investigate
yta comments <url> --limit 200 -o comments.txt
```

## Part 1 — The CLI

### Engine

**yt-dlp does everything.** One dependency covers all four data sources:

| Need | yt-dlp mechanism |
|---|---|
| Transcripts | `--skip-download --write-auto-subs` (VTT) |
| Search | `ytsearchN:<query>` pseudo-URL |
| Metadata | `--dump-json` |
| Comments | `--write-comments` with `max_comments` extractor arg |

Alternatives considered and deferred: `youtube-transcript-api` (lighter, but frequently IP-blocked from cloud IPs with `RequestBlocked`), `youtube-comment-downloader` (redundant once yt-dlp handles comments). yt-dlp is the most actively maintained scraper against YouTube's changes, so consolidating on it minimizes breakage.

### Commands

| Command | Purpose |
|---|---|
| `yta transcript <url>` | Fetch transcript. `--timestamps` for timed lines, plain prose by default. Defaults to the video's original language; `--lang <code>` overrides (e.g., a translated track). |
| `yta search <query> -n 20` | YouTube search results as a list: title, URL, channel, date, views. |
| `yta meta <url>` | Video metadata: title, channel, upload date, duration, views, likes. |
| `yta comments <url> --limit 200 --sort top` | Comments with author, text, like count, date. |
| `yta channel <url> --limit 50` | Recent videos of a channel — the natural starting point for creator-level analysis. |

### Agent-Friendly Output Contract

The primary user of this CLI is an LLM, which dictates the design:

- **Two output modes everywhere.** Default: grep-able plain text. `--json`: structured output with stable schemas.
- **File output.** `-o <file>` on every command. Dumping a full transcript to stdout burns the agent's context window; the intended pattern is *write to file, then grep*.
- **Error taxonomy.** Distinct, one-line, parseable errors with meaningful exit codes: no subtitles exist, subtitles disabled, video private, age-restricted, IP blocked/rate limited. The agent must be able to read the error and change strategy.
- **Quality `--help` text.** The agent learns the tool from `--help`; it is documentation, not decoration.
- **Deterministic, quiet output.** No progress bars or noise on stdout; diagnostics go to stderr.

### The Invisible Hard Work

- **VTT deduplication.** Auto-generated subtitles repeat lines with overlapping cues; raw VTT is ~60% duplicated. Cleaning this into readable prose is the most effort-intensive part of the transcript command.
- **Disk cache.** Keyed by video ID under `~/.yta/cache/`. Agents re-run commands constantly; caching improves speed and reduces IP-ban risk.
- **Language handling.** Language-agnostic by default: the transcript command targets the video's original language, with an explicit fallback chain of manual subs → auto-generated subs → auto-translated. `--lang <code>` overrides when a specific or translated track is wanted.

## Part 2 — The Harness (separate project)

Three ways to build it, in order of increasing cost. Graduate only when the previous level falls short:

1. **No code.** Hand the CLI to Claude Code (or any coding agent) with a `CLAUDE.md`/skill file documenting the commands and workflows. The agent calls `yta` via bash. This is also the integration test for Part 1's design.
2. **Claude Agent SDK.** A programmable `ScraperHarness(prompt)` function — an agent loop with bash access out of the box; the CLI becomes a tool with zero wrapper code.
3. **LangChain.** Worth it mainly for provider flexibility — e.g., running cheap filter/classify workers (`filterout(input_text, target_context) -> list[str]`) on free-tier models like Gemini Flash, Groq, Cerebras, or OpenRouter's `:free` endpoints, orchestrated alongside the main agent. Each CLI command wraps as a tool function.

The `CLAUDE.md` written for level 1 is a first-class deliverable: commands, typical workflows ("dump transcript to file, then grep"), and what to do on each error class.

## Roadmap

- **Phase 1 — Core CLI.** Python + Typer, yt-dlp in library mode. `yta transcript`, `yta search`, `yta meta`. VTT deduplication included. Manual testing.
- **Phase 2 — Agent hardening.** `yta comments`, `yta channel`, disk cache, `--json` mode, full error taxonomy. Then the integration test: give the CLI to an agent via bash with a `CLAUDE.md` and iterate on whatever confuses it.
- **Phase 3 — Optional expansion.** Only if needed: a `yta filter` command running LLM filter workers on free-tier models; a standalone harness (Agent SDK or LangChain); broader sources beyond YouTube (Reddit via PullPush, general web via Crawlee/Playwright + Trafilatura or Jina Reader). The generalized `ScraperHarness` only earns its name at this stage.

## Out of Scope (for now)

Deliberately deferred from the original brainstorm to keep Phase 1 shippable:

- Reddit and general-web scraping (PullPush, Playwright, Crawlee, Trafilatura, Jina Reader, MarkItDown)
- In-CLI LLM analysis — the CLI fetches data; the agent *is* the analyzer. LLM-powered filtering enters only in Phase 3, as a separate command, to keep API-key and rate-limit concerns out of the core tool.

## Tech Stack

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.11+ | yt-dlp is Python-native; library mode beats subprocess calls |
| CLI framework | Typer | Subcommands, auto-generated `--help`, minimal boilerplate |
| Fetch engine | yt-dlp | One dependency for transcripts, search, metadata, comments |
| Cache | Flat files under `~/.yta/cache/` | Simple, inspectable, keyed by video ID |
| Env & packaging | uv | Locked deps (`uv.lock`), fast sync, `uv run yta ...` |
