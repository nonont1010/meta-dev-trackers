# Tasks

Normative plan: `plan.md`. Contracts: `contracts/api.md`, `data-model.md`.

Wave A (alone): Task 1. Its tests import nothing from Tasks 2–5.
Wave B (parallel, disjoint files, after Wave A is PASS): Tasks 2–5.
Wave C (after Wave B): Task 6.

No task runs `git`. No task edits another task's files or the upstream tracker checkouts. No task adds a dependency.

## Verify line

```bash
PYTHON=/usr/bin/python3 scripts/verify.sh --only <stages...>
```

Report format, at most 10 lines: `status`, files changed, the verify line's one-line output, blockers.

## Task 1 — core

Model: `claude-sonnet-5-thinking-high`.

Owns: `src/metatrack/{errors,clock,model,store,commands,bindings,loc}.py` and the tests listed in `plan.md` Task 1, plus fixtures.

## Task 2 — CLI

Model: `composer-2.5-fast`.

Owns: `src/metatrack/cli.py`, `src/metatrack/__main__.py`, `tests/smoke/test_help.py`, `tests/system/test_cli.py`.

## Task 3 — TUI

Model: `composer-2.5-fast`.

Owns: `src/metatrack/tui.py`, `tests/unit/test_tui_frame.py`.

## Task 4 — web

Model: `claude-sonnet-5-thinking-high`.

Owns: `src/metatrack/web.py`, `src/metatrack/resources/index.html`, `tests/system/test_web.py`, `tests/security/test_http_files.py`.

## Task 5 — GUI

Model: `composer-2.5-fast`.

Owns: `src/metatrack/gui.py`, `tests/unit/test_gui_layout.py`.

## Task 6 — parity

Model: `claude-sonnet-5-thinking-high`. Starts after wave 1.

Owns: `tests/integration/test_surface_parity.py`, `tests/integration/test_compat.py`. Starts after Wave B, not after Wave A.

## Wave D — studio, book, sidekick

Shipped. Spec: `08-studio-book-sidekick.md`. Later waves shipped in `spec/04-transcript-scraping/`, `spec/05-build-topology/`, `spec/06-recording/` (including `mp4-export.md`), and `spec/07-mcp-awareness/`.
