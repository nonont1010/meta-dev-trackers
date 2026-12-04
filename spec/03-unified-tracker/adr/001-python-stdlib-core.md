# ADR-001: One Python stdlib core, four adapters

**Status:** Accepted · **Date:** 2026-12-02

## Context

`spec/02-goals.md` asks for one tracker with a CLI, a TUI, a GUI, and a web UI that aligns swarm-tracker (`46ab9b8`), build-tracker (`371bda2`), and gantt-swarm-tracker (`dda6861`). Those programs already disagree on language, port, and file format. Agents drive them by appending small files from a shell.

## Decision

The product is the `metatrack` package. Command name: `meta-track` (`python -m metatrack`, and `bin/meta-track`). Persistence stays files under `<root>/.tracker/` in the gantt/swarm layout, which build-tracker tasks import into. Every mutating operation is a function in `commands.py`. CLI, TUI, GUI, and HTTP only parse input and render `Snapshot`. No third-party runtime dependency. Verification uses `PYTHON=/usr/bin/python3`.

## Consequences

- Existing `.tracker/` trees from swarm and gantt load without a migration.
- Build-tracker `status.json` is imported, not used as the live store. Rewinding a task to `pending` after a terminal event is rejected (`InvalidTransition`); build-tracker allows that rewind.
- MP4 capture, Tron palettes, and Antigravity transcript scraping stay out of this milestone (exclusion table in `contracts/api.md`). The sound studio was first excluded here, then shipped in Wave D (`08-studio-book-sidekick.md`). Transcript scraping is specified in `spec/04-transcript-scraping/`.
- A host whose Python has no Tk cannot run the GUI driver. Layout tests still run. On this machine, `/usr/bin/python3` has Tk and `DISPLAY=:0`.

## Defense

### Stability

Event files are append-only (`O_APPEND`). Plan, check, and token files are written to a temp file in the same directory and `os.replace`d while an exclusive lock is held. A crash before replace leaves the previous file. Readers skip a bad JSONL line and do not rewrite it. `/files` and artifact paths go through `resolve_artifact`, which realpaths and refuses anything outside `<root>/out` and `<root>/dist`.

### Critic

"Node already has the rich dashboard; rewriting it in Python drops the Gantt." The milestone's contract is the shared protocol and four surfaces over one dispatcher, not a pixel port of the Gantt skin. The web adapter renders the same `Snapshot` (phases, agents, bars, checks, tokens, feed). A later milestone can port the SVG Gantt without a new store. Revisit if a surface cannot call `commands.py` without copying a rule.

## Enforced by

`tests/unit/test_reduce.py` (derived state), `tests/torture/test_store_faults.py` (replace and lock), `tests/security/test_paths.py` (`resolve_artifact`), `tests/integration/test_surface_parity.py` (one table, CLI and HTTP).
