# Testing

[← Docs](README.md)

## Table of contents

- [Gate](#gate)
- [Tiers](#tiers)
- [What a skip means](#what-a-skip-means)

## Gate

```bash
PYTHON=/usr/bin/python3 scripts/verify.sh --quick
PYTHON=/usr/bin/python3 scripts/verify.sh
```

The script prints one line. `PASS` means every selected stage exited 0 and no stage reported a skip. `FAIL` names the stages and one `fail.txt`.

`--only`, `--tier`, `--match`, `--failed`, `--list`, `--status`, and `--report` select or inspect a run. Details land in `target/verify/`, which is gitignored.

### Linux without system Tk or a display

On a Linux box whose Python cannot import tkinter, or which has no X display, run the full gate with a `uv`-managed Python (it ships its own Tk) under a virtual X server. This needs `uv` and `xvfb-run`. From the repo root:

```bash
venv="$(mktemp -d)/venv"
uv venv --python-preference only-managed --python 3.12 "$venv"
uv pip install --python "$venv/bin/python" pytest
PYTHON="$venv/bin/python" xvfb-run -a scripts/verify.sh
```

This tests against the Tk bundled with that Python, not the system Tk.

## Tiers

| Tier | What it holds |
|---|---|
| lint | `compileall` on `src` and `tests` |
| smoke | `--help`, and the Pages link check |
| unit | model, store, commands, TUI frame, GUI layout |
| integration | CLI and HTTP hash parity, fixture load |
| system | CLI workflows and the HTTP server |
| perf | snapshot of 100 agents |
| stress | concurrent appends and plan writes |
| torture | crash before replace, stale lock, corrupt plan |
| security | id traversal and the `/files` jail, the `host scan` subprocess rules, client URL guard |

Recording (Wave G) cases TC-REC01 to TC-REC11 are listed in [spec/06-recording/spec.md](../spec/06-recording/spec.md). They cover config bounds, limits and stop reasons, upload validation, the 413 and cross-origin refusals, CLI and HTTP parity, and a simulated 24 h of state frames.

Wave F (build topology and remote work) cases TC-HOST01 to TC-HOST08, TC-TOPO01 to TC-TOPO04, TC-SCAN01 to TC-SCAN02, TC-REM01 to TC-REM04 and TC-P06 are listed in [spec/05-build-topology/spec.md](../spec/05-build-topology/spec.md). They cover host detection from fake probes, the host tree, `host scan` with a fake runner, client mode against a test server, and the rule that a remote scrape sends no transcript text.

Wave H (MCP awareness) cases TC-MCP01 to TC-MCP11 are listed in [spec/07-mcp-awareness/spec.md](../spec/07-mcp-awareness/spec.md). They cover discovery in every harness config shape, canaries that must never appear in any output, bad and oversize config, Claude `projects` matching through a symlink, harness stamping, transcript usage counts, the host record and snapshot, parity across `show`, TUI and GUI, the dashboard rendering a hostile server name as text (`tests/unit/test_dashboard_mcp.py`, TC-MCP10), and a 200 ms discovery budget.

## What a skip means

A skip fails the stage. A missing Tk install should fail the GUI test on that interpreter, not skip it. Use a Python that imports tkinter when you run the full gate.
