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
| security | id traversal and the `/files` jail |

Recording (Wave G) cases TC-REC01 to TC-REC11 are listed in [spec/06-recording/spec.md](../spec/06-recording/spec.md). They cover config bounds, limits and stop reasons, upload validation, the 413 and cross-origin refusals, CLI and HTTP parity, and a simulated 24 h of state frames.

## What a skip means

A skip fails the stage. A missing Tk install should fail the GUI test on that interpreter, not skip it. Use a Python that imports tkinter when you run the full gate.
