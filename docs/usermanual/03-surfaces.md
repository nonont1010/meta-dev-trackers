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
| `B` `S` `n` | book, studio, feedback |

The frame is plain text and includes the mix line. `B`, `S`, and `n` open the book, studio, and feedback panels. The terminal does not play audio.

## GUI

`bin/meta-track gui` opens a Tk window with one button per binding whose kind is `button`, plus Ctrl-Q. The window lists the same agent ids as the snapshot. Tests build the window with `withdraw()` and never enter `mainloop`.

## Web

`bin/meta-track serve` listens on `127.0.0.1:4780` unless you pass `--host` and `--port`. The page reads `/api/state` and `/api/stream`. The timeline is one band per phase lane, with each agent drawn from that lane. Play starts the four-channel studio (melody, bubbles, magnetosphere, drone) only after a click, and only when reduced motion is off. Channel levels and tempo come from the snapshot mix. Episode buttons change the scale and timbre. `/sidekick.js` is the same form for a preview page whose origin is listed in `previewOrigins`. Only the feedback routes accept those origins. Every other POST refuses a request whose `Origin` is not the tracker's own with 403 `bad_origin`. A request with no `Origin`, such as one from curl or a script, is accepted.
