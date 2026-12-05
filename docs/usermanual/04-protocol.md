# The file protocol

[← Back to Project README](../../README.md) · [Manual](README.md)

## Table of contents

- [Layout](#layout)
- [Events](#events)
- [Plan](#plan)
- [Compatibility](#compatibility)

## Layout

Everything the tracker owns is under `<root>/.tracker/`. Add that directory to the project's ignore file. It includes `.tracker/recording.json` (recording limits) and `.tracker/recordings/` (audio, page snapshots and state frames, which can be large and private). If you track `.tracker` in git, ignore `.tracker/recordings` at least. `metatrack` does not delete event files when you re-init with `--force`.

## Events

One JSON object per line:

```json
{"t":"2026-12-02T15:00:00.000Z","agent":"api","state":"progress","pct":40,"msg":"routes landed"}
```

A line that is not JSON is skipped and left in the file. Concurrent appends are one `write` each.

## Plan

`plan.json` holds `project`, `tagline`, `startedAt`, optional `appUrl` and `appLabel`, `phases`, and `agents`. Unknown keys are kept. `appUrl` is stored even when it is not a safe link. Surfaces only turn `http://`, `https://`, and single-slash paths into links.

## Compatibility

A directory written by swarm-tracker or gantt-swarm-tracker loads. `kind` defaults to `agent` when it is missing. build-tracker `status.json` is not read in place. Use `import-tasks` on the original `tasks.json`.
