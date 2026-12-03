# The four surfaces

[← Back to Project README](../../README.md) · [Manual](README.md)

## Table of contents

- [CLI](#cli)
- [TUI](#tui)
- [GUI](#gui)
- [Web](#web)

## CLI

`bin/meta-track` or `python -m metatrack` with `PYTHONPATH=src`. The full flag list is [running.md](../running.md).

## TUI

`bin/meta-track tui`

| Key | Action |
|---|---|
| `j` / Down | Next agent |
| `k` / Up | Previous agent |
| `?` | Help, listing every binding |
| `q` | Quit |
| `r` | Refresh |
| `i` `e` `b` `c` `p` `t` `m` `f` `u` | init, event, set, check, phase, tokens, import, manifest, app |

The frame is plain text. Audio and the project book are not in this version.

## GUI

`bin/meta-track gui` opens a Tk window with one button per binding whose kind is `button`, plus Ctrl-Q. The window lists the same agent ids as the snapshot. Tests build the window with `withdraw()` and never enter `mainloop`.

## Web

`bin/meta-track serve` listens on `127.0.0.1:4780` unless you pass `--host` and `--port`. The page reads `/api/state` and `/api/stream`. It writes text into elements that already exist. It does not play sound and it does not draw a Gantt chart.
