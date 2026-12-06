# Architecture

[← Docs](README.md)

## Table of contents

- [Shape](#shape)
- [Modules](#modules)
- [Snapshot](#snapshot)
- [Disk](#disk)
- [Recording](#recording)
- [Hosts and remote work](#hosts-and-remote-work)
- [Derived state](#derived-state)

## Shape

```
CLI ──┐
TUI ──┼── commands.py ── store.py ── <root>/.tracker/
GUI ──┤         │
WEB ──┘         └── model.py  (pure reduce, hash, manifest)
```

Adapters parse input and render a snapshot. They do not open `.tracker` files themselves. The web file route is the exception, and it calls `resolve_artifact` before reading bytes.

![Four surfaces into one core](assets/examples/architecture-overview.svg)

A larger drawing is in [diagrams/](diagrams/README.md).

## Modules

| Module | Role |
|---|---|
| `model` | Validation, derived agent state, manifest compile, token rollup, snapshot hash |
| `store` | Append-only events, atomic plan/check/token writes, path jail |
| `commands` | The only mutators: init, event, set, check, phase, tokens, import, manifest, app, docs, presets, feedback, snapshot |
| `studio` | Scales, episodes, mix, preset upsert. Playback is `resources/studio.js` |
| `docs` | Project book jail: `README.md` and `docs/**/*.md` |
| `recording` | Studio recording: config, audio chunks, shots, state frames, limits, `tick` |
| `feedback` | Append-only `.tracker/feedback.jsonl` |
| `bindings` | One key and button table for the TUI and the GUI |
| `hosts` | Host detection through an injectable probe, `normalize_arch`, `validate_host_record`, and `scan_host` with an injectable runner. `SubprocessRunner` is the only code that starts a process |
| `client` | Client mode: `urllib` only, loopback URL guard, no proxy, no redirect, 64 MiB response cap, sends `X-Tracker-Host` and `X-Tracker-Remote` |
| `transcripts` | Linked-session transcripts: `read_counts` (parse, client side) and `accept_samples` (validate and apply, server side) |
| `cli` | argv, exit codes, aliases, and the client-mode dispatch |
| `tui` | `frame` and `apply_key`. `curses` is imported only inside `run_tui` |
| `gui` | `layout` and a Tk window. Tests never call `mainloop` |
| `web` | Loopback HTTP, SSE when the snapshot hash changes, static `resources/index.html` |
| `clock` | `system_now()` reads `TRACKER_NOW` when it is set |

`__init__.py` exports only `__version__`.

## Snapshot

`snapshot()` returns project, phases, agents, counts, progress, feed, checks, gallery, artifacts, token summary, `feedback`, `studio`, and a SHA-256 `hash`. The hash drops `serverTime`, `hash`, and `root`, so two directories with the same files and the same clock match. CLI `--json` and `GET /api/state` are compared on that hash. `feedback` in the snapshot omits `surface` so a CLI add and a web post of the same text hash the same. The jsonl line still records `surface`.

## Disk

```
<root>/.tracker/plan.json
<root>/.tracker/events/<id>.jsonl
<root>/.tracker/checks/<name>.json
<root>/.tracker/tokens/<id>.json
<root>/.tracker/sound-presets.json
<root>/.tracker/feedback.jsonl
<root>/.tracker/recording.json
<root>/.tracker/recordings/<id>/
```

Agent, phase, and check ids match `^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$`. Messages longer than 2000 characters are stored truncated and the result sets `truncated` true.

## Recording

```
page ── POST raw chunks ──> web ── recording.py ──> .tracker/recordings/<id>/
serve loop ── tick every 1 s while active ──> recording.py ── state frame ──> states.jsonl
```

The page records audio with `MediaRecorder` and posts each chunk as a raw body to `/api/recordings/<id>/audio`. Shots go to `.../shot`. `web` hands the bytes to `recording.py`, which checks the limits and writes under `.tracker/recordings/<id>/`. `serve` runs `tick` every second while a recording is active, and looks for one every 5 seconds when none is. `tick` stops a recording that reached its age limit and writes a state frame when one is due. The TUI and GUI refresh and `meta-track record tick` call it too. It is safe with several callers, because the meta update runs under the store lock.

Files are served only through `audio_stream` and `shot_path`, which validate the id and index and never join a request path. The snapshot carries only `studio.recording = {active, count}`, which changes on start, stop and delete, not on each chunk. See [spec/06-recording/spec.md](../spec/06-recording/spec.md).

## Hosts and remote work

```
laptop: serve (127.0.0.1:4780) <== ssh -R ==> build-arm1: meta-track --url http://127.0.0.1:4780
                                              (parses transcripts here, posts counts only)
container or VM with the project mounted ──> .tracker/ directly (via: shared-fs)
```

Host records are in `.tracker/hosts/<id>.json`. The snapshot has a `hosts` list, and `topology()` turns it into a tree: metal, then VMs, then containers, with agents on each and an `unplaced` root for agents with no host. Orphans and cycles are marked, not followed. The server stays on loopback with no auth (ADR-003). A remote CLI reaches it through `ssh -R`, and `POST /api/host`, `/api/event` and `/api/set` read the `X-Tracker-Host` and `X-Tracker-Remote` labels. A remote scrape reads `GET /api/scrape/links`, then posts counts to `POST /api/scrape/samples` (at most 1000 per post). `host scan` is the only command that runs a subprocess.

### MCP awareness (Wave H)

`mcp.discover(root)` reads harness config files (JSON, JSONC, TOML) and returns records with `harness`, `scope`, `source`, `name`, `transport`, `command`, `urlHost`, `enabled`, plus errors. It never starts a server and never reads `args`, `env`, `headers`, full URLs or tokens. `host register` stores the records as `mcp` on the host record. `parse_claude` counts `mcp__<server>__<tool>` calls, and a scrape stores `mcp: {server: calls}` on the agent. The model builds `agents[].mcp` as `{configured, used}`: the enabled names on the agent's host for its harness, and the last scrape counts. Contract: [spec/07-mcp-awareness](../spec/07-mcp-awareness/spec.md).

## Derived state

The last event that is not a `note` decides. `start` and `progress` are `running`. `done` forces percent 100. No events means `queued`, which `show` prints as `pending`. Only notes means `running`. `set ID pending` is allowed only while the task is still queued. `set` on an unknown id does not create an unplanned agent. `event` does.
