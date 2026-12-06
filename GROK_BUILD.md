# AI meter — start instructions for Grok Build

Read this first, every session.

This project was built with Grok Build.

## Where you may work
- Work **only** in this git repo (the checked-out clone).
- Never read, list, or touch private data folders outside this repo.

## Safety rules (always)
- Never read `~/.codex/auth.json` or `~/.grok/auth.json`.
- Never call `wham/usage`.
- Codex logs are private: extract numbers only, never print contents.
- SQLite read-only only (`mode=ro`) if you open a real database.
- Do not change an already installed dashboard or display page outside this repo.
- Do not touch the installed launchd job. The maintainer installs it with `scripts/install.sh` (the older name `scripts/installera.sh` still works).

## Data and tests
- Use only made-up test data (demo mode and fixtures in `tests/`). Never commit `data/`, logs, databases, or generated HTML reports.
- Run `python3 -m unittest discover -s tests` (or `python3 tests/test_meter.py`) before you say you are done.

## Delivery
- Leave the changes as a commit on your own branch (for example `grok/<short-name>`), never directly on `main`. The maintainer reviews and merges.
- No `git push`. The maintainer pushes to GitHub (henkemail/ai-matare) after review.
- The wish list stays outside this repo.
- Build generally: no special cases.

## Before the maintainer installs
- Always take a backup first: copy the clone to a backup directory outside the repo, for example `tar czf /path/to/backups/ai-matare-src-$(date +%Y%m%d-%H%M%S).tar.gz -C /path/to/parent ai-matare`.

## Start command
```
cd <the checked-out clone> && grok --sandbox workspace --deny "Bash(git push*)" "Read GROK_BUILD.md and follow it. Task: <describe the task>"
```
(Without `--always-approve`, so you approve each step.)

## Names
- Package: `ai_meter`. Entry point: `meter.py`. `matare.py` is a shim so the installed job can keep running `python3 matare.py samla`.
- Commands: `collect` (alias `samla`), `report` (`rapport`), `latest` (`senaste`), `codex-manual` (`codex-manuell`), `demo`.
- Data directory: `AI_METER_HOME`, else `AI_MATARE_HOME`, else an existing `~/Library/Application Support/ai-matare`, else `~/Library/Application Support/ai-meter`.
- Launchd label stays `se.idealis.ai-matare`. Logs stay in `~/Library/Logs/ai-matare`.
