# Recording progress

[← Back to Project README](../../README.md) · [Manual](README.md)

## Table of contents

- [Events](#events)
- [Build-tracker set](#build-tracker-set)
- [What show prints](#what-show-prints)

## Events

```bash
bin/meta-track --root . api progress 40 "routes landed"
bin/meta-track --root . api note "paused for review"
bin/meta-track --root . api done "tests pass"
```

A note does not change the derived state. `done` stores percent 100. Percent must be an integer from 0 to 100 when you pass one.

If the agent id is a command name (`set`, `show`, `plan`, …), use the explicit form `event SET start "..."`.

## Build-tracker set

`set` only updates an id that is already in the plan.

```bash
bin/meta-track --root . import-tasks tasks.json
bin/meta-track --root . set T1 running "started"
bin/meta-track --root . set T1 done "landed"
```

`pending` after the task has started exits 1 with code `cannot_rewind`.

## What show prints

`<id> <buildState> <name> <lastMsg>`

`queued` is printed as `pending`. `blocked` stays `blocked`. Add `--json` for the command result, including `snapshotHash`.
