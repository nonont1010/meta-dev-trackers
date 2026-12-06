# How-to

[← Docs](README.md)

## Table of contents

- [Start a project](#start-a-project)
- [Record an agent](#record-an-agent)
- [Import build-tracker tasks](#import-build-tracker-tasks)
- [Open the web page](#open-the-web-page)
- [Record a studio session](#record-a-studio-session)
- [Track agents on another machine](#track-agents-on-another-machine)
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

## See which MCP servers agents use

Run `meta-track mcp` to list the MCP servers that Claude, Antigravity, Gemini, Cursor, Codex, Grok, pi and opencode have configured here. Add `--harness cursor` to show one harness, or `--json` for scripts. A disabled server shows `off`.

Tell the tracker which harness an agent runs. Pass `--harness cursor` to `event`, or set `TRACKER_HARNESS`. Under Claude Code (`CLAUDECODE=1`) the harness is `claude` by default.

```bash
meta-track host register          # saves this machine's servers on its host record
meta-track event api start "go" --harness codex
meta-track scrape                 # counts mcp__server__tool calls in Claude transcripts
meta-track show                   # one mcp: line per agent
```

The dashboard shows chips on each agent row (used servers with counts first, then configured ones) and lists each host's servers by harness in the Hosts panel. Plugin servers and claude.ai connectors are in no config file, so they show only once used.

## Track agents on another machine

The server stays on `127.0.0.1`. A remote machine reaches it through an SSH reverse tunnel, and `meta-track` runs there in client mode.

```bash
laptop$ meta-track serve
laptop$ ssh -R 4780:127.0.0.1:4780 build-arm1
build-arm1$ export TRACKER_URL=http://127.0.0.1:4780
build-arm1$ meta-track host register
build-arm1$ meta-track event api start "cross build"
build-arm1$ meta-track scrape
```

- `host register` posts the detected facts. The server records `remote: true` and `via: "ssh-tunnel"` from the `X-Tracker-Host` and `X-Tracker-Remote` headers. This is a label, not a login.
- `scrape` reads the transcript on the remote machine and posts counts only. No transcript text is sent.
- `sessions` in client mode lists that machine's sessions and sends nothing.
- `init`, `plan`, `serve`, `tui`, `gui`, `docs`, `preset`, `recordings`, `host add|rm|scan`, and `record config|tick` give `not_remote`. Run them on the laptop.
- The client accepts only `127.0.0.1`, `::1`, or `localhost`. Anything else is `bad_url`. `--allow-insecure-url` overrides this and warns on every call. Use it only on a trusted lab network.
- Check the result with `meta-track hosts --tree` on the laptop.

Containers and VMs that mount the project directory need no tunnel. They write `.tracker/` directly. Name the parent so they nest under it:

```bash
container$ export TRACKER_PARENT_HOST=build-arm1
container$ meta-track host register --as ci-box
```

Their `via` is `shared-fs`.

To list the containers and VMs on a machine, run `meta-track host scan [--parent ID]`. It runs `docker`, `podman`, and `virsh` (5 s timeout each, no shell, read-only) and registers what it finds. A missing tool is skipped. A failure is listed under `errors`. This is the only command that starts a subprocess.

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
| `meta-track: bad_url` | `TRACKER_URL` is not loopback | Use the `ssh -R` recipe, or `--allow-insecure-url` on a trusted network |
| `meta-track: not_remote` | The command needs the local machine | Run it on the machine that holds `.tracker/` |
| Hash differs across two machines | `TRACKER_NOW` was not set and the clock differed | Export the same `TRACKER_NOW` for both runs |
