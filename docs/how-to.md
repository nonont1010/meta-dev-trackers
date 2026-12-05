# How-to

[← Docs](README.md)

## Table of contents

- [Start a project](#start-a-project)
- [Record an agent](#record-an-agent)
- [Import build-tracker tasks](#import-build-tracker-tasks)
- [Open the web page](#open-the-web-page)
- [Record a studio session](#record-a-studio-session)
- [Compile a swarm manifest](#compile-a-swarm-manifest)
- [Run the gate](#run-the-gate)
- [Troubleshooting](#troubleshooting)

These commands were run from a checkout with `PYTHONPATH=src` and `/usr/bin/python3` before this page was written.

## Start a project

```bash
python3 -m metatrack --root /path/to/project init "Demo"
```

Expected: exit 0, and `/path/to/project/.tracker/plan.json` exists with `"project": "Demo"`. A second `init` without `--force` exits 1.

## Record an agent

```bash
python3 -m metatrack --root /path/to/project api start "reading the contract"
python3 -m metatrack --root /path/to/project api progress 40 "routes landed"
python3 -m metatrack --root /path/to/project show
```

Expected `show` line:

```text
api running api routes landed
```

`api` was not in the plan, so `event` records an unplanned agent. `set` would refuse that id until it is imported or listed in the plan.

## Import build-tracker tasks

`tasks.json`:

```json
[
  {"id": "T1", "title": "Implement parser", "model": "any"}
]
```

```bash
python3 -m metatrack --root /path/to/project import-tasks tasks.json
python3 -m metatrack --root /path/to/project set T1 done "landed"
python3 -m metatrack --root /path/to/project show
```

Expected line:

```text
T1 done Implement parser landed
```

## Open the web page

```bash
python3 -m metatrack --root /path/to/project serve
```

Open `http://127.0.0.1:4780/`. There is no login. Do not pass `--host 0.0.0.0` on a network you do not trust. Stop the process with Ctrl-C. If the port is taken, pick a free port with `--port`. `--port 0` is not supported.

## Record a studio session

Limits and defaults are in [running](running.md#recording).

From the web page:

1. Run `serve` and open `http://127.0.0.1:4780/`.
2. In the Studio panel, press Play once. Browsers start audio only after a click.
3. Tick "with snapshots" if you want page images. The browser asks you to pick a screen or tab. Choose one, or cancel to record without shots.
4. Press Record. The panel shows elapsed time and size.
5. Press Stop. The recording appears in the list. Play the audio, look at the shot strip, or delete it there.

To change limits first, use the config form in the same panel.

From the CLI:

```bash
python3 -m metatrack --root /path/to/project record config --max-hours 2 --state-every 30
python3 -m metatrack --root /path/to/project record start --label "demo"
python3 -m metatrack --root /path/to/project record status
python3 -m metatrack --root /path/to/project record stop
python3 -m metatrack --root /path/to/project recordings
```

`record status` prints `not recording` when nothing is active. A recording started from the CLI keeps state frames only. State frames are written by `serve`, or by `record tick`, which you can run from cron. Delete one with `recordings rm ID`. In the TUI press `R`; in the GUI press `record`.

Files land in `.tracker/recordings/<id>/`. Consider adding `.tracker/recordings` to `.gitignore`.

## Compile a swarm manifest

The manifest needs a `## @preamble` section and agent headings `## id | model | phase | role | Name`, each with an `owns:` line. See `tests/fixtures/SWARM.md`.

```bash
python3 -m metatrack --root /path/to/project plan --manifest docs/swarm/SWARM.md
```

Prompt files land in `docs/swarm/prompts/` under that project root.

## Run the gate

```bash
PYTHON=/usr/bin/python3 scripts/verify.sh --quick
PYTHON=/usr/bin/python3 scripts/verify.sh
```

A passing run prints one line, `PASS <n>/<n> <seconds>s`. A skip fails the run. On failure, read only the `fail.txt` path named in the `FAIL` line.

## Troubleshooting

| Symptom | Cause | Remedy |
|---|---|---|
| `Address already in use` | Something is bound to 4780 | `serve --port 4791` |
| `No module named '_tkinter'` | This Python was built without Tk | Point `PYTHON` at an interpreter that imports tkinter |
| `meta-track: bad_id` | The id has a slash, a space, or a leading dot | Use `event` with an id matching the pattern in [architecture](architecture.md) |
| `meta-track: unknown_task` | `set` before the id is in the plan | `import-tasks` or `plan` first |
| `meta-track: cannot_rewind` | `set ID pending` after the task started | Leave the history; start a new id if you need a fresh row |
| `meta-track: recording_active` | A recording is already running | `record stop`, then start again |
| `meta-track: quota_full` | Recordings use `maxTotalBytes` or more | `recordings rm ID`, or raise `--total-gb` |
| Hash differs across two machines | `TRACKER_NOW` was not set and the clock differed | Export the same `TRACKER_NOW` for both runs |
