# Architecture

[← Docs](README.md)

## Table of contents

- [Shape](#shape)
- [Modules](#modules)
- [Snapshot](#snapshot)
- [Disk](#disk)
- [Recording](#recording)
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
| `cli` | argv, exit codes, aliases |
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

## Derived state

The last event that is not a `note` decides. `start` and `progress` are `running`. `done` forces percent 100. No events means `queued`, which `show` prints as `pending`. Only notes means `running`. `set ID pending` is allowed only while the task is still queued. `set` on an unknown id does not create an unplanned agent. `event` does.
