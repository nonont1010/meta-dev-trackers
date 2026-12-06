# The four surfaces

[← Back to Project README](../../README.md) · [Manual](README.md)

## Table of contents

- [CLI](#cli)
- [TUI](#tui)
- [GUI](#gui)
- [Web](#web)

## CLI

`bin/meta-track` or `python -m metatrack` with `PYTHONPATH=src`. The full flag list is [running.md](../running.md). `show` has a host column after the state. `host`, `host register|add|rm|scan`, and `hosts [--tree]` manage hosts. `--url URL` (or `TRACKER_URL`) sends a command to a server on loopback; see [how-to](../how-to.md#track-agents-on-another-machine). `mcp [--harness H] [--json]` lists the MCP servers configured on this machine; `show` and `hosts --tree` print `mcp:` lines (see MCP servers below).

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
| `T` | Scrape every linked transcript; the result shows on the last line |
| `R` | Start or stop a studio recording; the studio panel shows the status line |
| `H` | Hosts panel: the host tree, indented two spaces per level, with the agents on each host |
| `L` | Sessions panel: this project's Antigravity and Claude Code sessions |

The frame is plain text and includes the mix line. `B`, `S`, `n`, and `L` open the book, studio, feedback, and sessions panels. The sessions panel is read-only; link from the CLI, GUI, or web. Each agent line ends with `seen 4m`, the time since its last event or transcript turn, and `quiet` when a running agent has been silent for more than 15 minutes. The terminal does not play audio.

## GUI

`bin/meta-track gui` opens a Tk window with one button per binding whose kind is `button`, plus Ctrl-Q. The `topology` button opens a hosts window with a Treeview of the host tree. The window lists the same agent ids as the snapshot. `scrape` reports what was written and skipped. `sessions` lists this project's sessions; pick one and press `link to ID` to link it to the agent selected in the main window. Agent rows show the same `seen` label as the TUI. Tests build the window with `withdraw()` and never enter `mainloop`.

Recording: the GUI has a `record` button that starts or stops a recording, and its studio dialog shows the status line. Limits and privacy are in [running.md](../running.md#recording).

## Web

`bin/meta-track serve` listens on `127.0.0.1:4780` unless you pass `--host` and `--port`. The page reads `/api/state` and `/api/stream`. The timeline is one band per phase lane, with each agent drawn from that lane. Play starts the four-channel studio (melody, bubbles, magnetosphere, drone) only after a click, and only when reduced motion is off. Channel levels and tempo come from the snapshot mix. Episode buttons change the scale and timbre. The agents table has a `seen` column. The Transcripts section has Scrape and Sessions buttons; each session row has an agent picker and a Link button. The Hosts panel (`id="hosts"`) draws the host tree with an arch badge, kind, `remote`, and the agents on each host. Agent rows show MCP chips: servers the agent used, with call counts, then configured ones. The Hosts panel lists each host's MCP servers by harness, with transport, command or URL host, and `off` when disabled. `serve --scrape-every 60` scrapes in the background so token counts stay current without a click. The Studio panel records: a Record button, elapsed time and size, a "with snapshots" checkbox, a list of recordings with audio playback, a shot strip and delete, and a config form. `/sidekick.js` is the same form for a preview page whose origin is listed in `previewOrigins`. Only the feedback routes accept those origins. Every other POST refuses a request whose `Origin` is not the tracker's own with 403 `bad_origin`. A request with no `Origin`, such as one from curl or a script, is accepted.

## MCP servers

The tracker shows which MCP servers an agent can reach and which it used. It reads harness config files (Claude, Antigravity, Gemini, Cursor, Codex, Grok, pi, opencode) and never starts a server. Set the agent's harness with `event --harness NAME` or `TRACKER_HARNESS`. `meta-track mcp` lists servers here, and `GET /api/mcp` returns the same as JSON. In the snapshot, `hosts[].mcp` holds the records and `agents[].mcp` holds `{configured, used}`. `used` comes from Claude transcripts at scrape time; other harnesses report none. The TUI and GUI agent detail show the same `mcp:` line as `show`.
