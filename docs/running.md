# Running

[← Docs](README.md)

## Table of contents

- [Prerequisites](#prerequisites)
- [Install](#install)
- [Commands](#commands)
- [Environment](#environment)
- [Exit codes](#exit-codes)
- [Web](#web)
- [Recording](#recording)

## Prerequisites

Python 3.11 or newer, standard library only. The desktop window needs Tk. On the machine where this was developed, `/usr/bin/python3` has Tk and the `python3` on `PATH` does not. Set `PYTHON` to an interpreter that can `import tkinter` before `meta-track gui`.

No pip packages are required to run the tracker. The test gate uses pytest, which is already installed for `/usr/bin/python3` on that machine. A checkout on another host can use a virtualenv with pytest; that environment is gitignored.

## Install

A checkout runs with no install step:

```bash
export PYTHON=/usr/bin/python3   # any Python 3.11+ with Tk if you want the GUI
bin/meta-track --help
```

`bin/meta-track` puts the checkout's `src` on `PYTHONPATH` and runs `python -P -m metatrack` in the folder you call it from. There is no package index release.

To get a `meta-track` command on your `PATH`, install the checkout:

```bash
uv tool install .                              # or: pipx install .
uv tool install --python /usr/bin/python3 .    # choose a Python with Tk for `meta-track gui`
```

In a virtualenv, `pip install .` does the same. The build downloads `setuptools`; the installed tracker still has no dependencies. The installed copy does not follow the checkout: after `git pull`, run `uv tool install --reinstall .`. `PYTHON` has no effect on the installed command.

## Commands

Global options may appear before or after the command: `--root DIR`, `--json`, `--url URL`, `--allow-insecure-url`.

| Command | Effect |
|---|---|
| `init [NAME] [--force]` | Create `.tracker/plan.json`. `--force` replaces the plan only. |
| `event AGENT STATE [PCT] MSG... [--harness NAME]` | Append one event. States: `start`, `progress`, `done`, `blocked`, `failed`, `note`. |
| `AGENT STATE [PCT] MSG...` | Same as `event`, unless `AGENT` is itself a command word. |
| `set ID pending\|running\|done\|failed [NOTE...]` | Build-tracker words. The id must already be in the plan. |
| `check NAME pass\|fail\|running\|skip [DETAIL...]` | Last write wins for that check. |
| `phase ID pending\|active\|done` | Update one phase. |
| `tokens AGENT INPUT CACHE_READ OUTPUT [CONTEXT_USED] [MODEL]` | Replace that agent's token sample. |
| `show` | One line per agent: `<id> <buildState> <name> <lastMsg>`. |
| `events AGENT` | Last 2000 kept events as JSON. |
| `import-tasks FILE` | Merge a build-tracker task list. |
| `plan --manifest FILE [--out REL] [--phase id=status,...]` | Compile a `SWARM.md` manifest. |
| `app URL [LABEL]` | Set the header link. `URL` of `-` clears it. |
| `docs [REL]` | List the project book, or print one markdown file. |
| `preset list` | User presets and the six builtin episodes. |
| `preset save --name NAME --episode ID [--scale ID]` | Upsert one preset by name. |
| `preset delete NAME` | Delete a user preset. Builtin episode names are refused. |
| `feedback [--status open\|ack]` | Newest comments. The default filter is `open`. |
| `feedback add TEXT [--target SEL]` | Append a comment. |
| `feedback ack ID` | Append an ack line for that id. |
| `scrape [ID] [--force]` | Read token counts from each linked agent's transcript into its token sample. Agents with a manual sample are skipped unless `--force`. |
| `sessions [--here]` | Recent Antigravity and Claude Code sessions, newest first. `--here` keeps sessions started in this project. |
| `link ID --harness antigravity\|claude --session SESSION` | Point an agent at a session, replacing any older `transcript` or `conversationId`. |
| `host` | This machine's architecture, OS, and VM or container status. Writes nothing. |
| `host register [--as ID] [--parent ID] [--label TEXT]` | Detect this machine and save it as a host. The id is `--as`, else `TRACKER_HOST`, else the short hostname when that is a valid id. |
| `host add ID --kind cloud\|metal\|vm\|container [--parent ID] [--label TEXT]` | Add a host by hand, such as a cloud account to group VMs under. |
| `host rm ID` | Remove a host. Its children show as orphans. |
| `hosts [--tree]` | Registered hosts, or the tree of hosts with the agents running on each. |
| `mcp [--harness H] [--json]` | List the MCP servers configured on this machine for this root: harness, scope, name, transport, command or URL host, `off` if disabled, then errors. Reads config files only. Writes nothing. `--json` prints `{servers, errors}`. |
| `host scan [--parent ID]` | Register running docker and podman containers and libvirt VMs. Runs `docker`, `podman`, and `virsh` with a 5 s timeout and no shell. The parent defaults to this host. |
| `record start [--label L]` | Start a recording. Only one can be active. |
| `record stop` | Stop the active recording. |
| `record status` | One line: `rec <id> <elapsed> <size> of <limit>, stops at <max>` or `not recording`. |
| `record tick` | Stop the active recording if it has reached a limit, and write a state frame if one is due. |
| `record config [--max-hours H] [--max-mb N] [--total-gb N] [--audio on\|off] [--bitrate N] [--chunk-sec N] [--states on\|off] [--state-every N] [--shots on\|off] [--shot-every N] [--shot-width N] [--shot-quality Q] [--shot-max-kb N] [--reset]` | Show or change `.tracker/recording.json`. `--reset` deletes it first. |
| `recordings` | List recordings, newest first, with total bytes. |
| `recordings rm ID` | Delete a stopped recording. |
| `serve [--host HOST] [--port PORT] [--scrape-every SECONDS] [--allow-host NAME]...` | Web UI. Default `127.0.0.1:4780`. `--scrape-every` (at least 5) runs `scrape` in the background. Requests whose `Host` header is not loopback, the `--host` address, or an `--allow-host` name get 403 `bad_host_header` (DNS-rebinding guard). |
| `tui` | Curses UI. |
| `gui` | Tk window. |

Aliases: `--init`, `--check`, `--phase`, `--tokens`.

`-h` or `--help` prints the help and runs nothing, including after a command (`meta-track serve --help`). For `event`, the agent shorthand, `set`, `check` and `feedback`, it counts only as the first or second word after the command or agent; later it is part of the message.

## Environment

| Variable | Meaning |
|---|---|
| `PYTHON` | Interpreter used by `bin/meta-track`. Default `python3`. |
| `TRACKER_ROOT` | Project directory when `--root` is omitted. |
| `TRACKER_NOW` | Clock override, `YYYY-MM-DDTHH:MM:SS.mmmZ`. Tests set this so hashes match. |
| `TRACKER_URL` | Client mode: send commands to the tracker server at this loopback URL. Same as `--url`. |
| `TRACKER_HOST` | Host id that `event` and `set` stamp on events. Default: the short hostname, when it is a valid id. |
| `TRACKER_HARNESS` | Harness that `event` stamps on the agent (`claude`, `antigravity`, `gemini`, `cursor`, `codex`, `grok`, `pi`, `opencode`). `--harness` wins. With neither, `CLAUDECODE=1` means `claude`. |
| `TRACKER_MCP_HOME` | Replaces the home directory for every MCP config path. Tests set it so they never read the real home. |
| `TRACKER_PARENT_HOST` | Parent host for `host register` inside a container or VM. |
| `TRACKER_AGY_HOME` | Antigravity home for `scrape` and `sessions`. Default `~/.gemini/antigravity-cli`. |
| `TRACKER_CLAUDE_HOMES` | Colon-separated Claude Code homes. Default `~/.claude` plus every `~/.claude-*` that has a `projects/` folder. |
| `TRACKER_CACHE_TTL` | `5m` prices cache writes at 1.25 × input; `1h` or unset uses 2.0. |

## Client mode

`--url URL` or `TRACKER_URL` sends each command to a running `serve` instead of writing `.tracker/`. The URL host must be `127.0.0.1`, `::1`, or `localhost`; reach a remote server with `ssh -R` (see [how-to](how-to.md#track-agents-on-another-machine)). `--allow-insecure-url` allows another host and prints a warning on every call. The client ignores proxies, refuses redirects, and reads at most 64 MiB of response. It sends `X-Tracker-Host` and `X-Tracker-Remote: 1`, so the server records `remote: true` and `via: "ssh-tunnel"`.

These work in client mode: `event`, `set`, `check`, `phase`, `tokens`, `show`, `events`, `import-tasks`, `app`, `link`, `scrape`, `host` (read-only facts) and `host register`, `hosts`, `feedback` (list, add, ack), and `record start|stop|status`. `sessions` lists this machine's sessions and sends nothing. `init`, `plan`, `serve`, `tui`, `gui`, `docs`, `preset`, `recordings`, `host add|rm|scan`, `record config|tick`, and `feedback --status` give `not_remote`. `scrape` parses transcripts on this machine and posts counts only.

## Exit codes

| Code | When |
|---|---|
| 0 | Success, including `--help`. |
| 1 | Validation, not found, or illegal transition. Stderr is `meta-track: <code>: <message>`. |
| 2 | Corrupt plan, lock timeout, storage error, or path escape. |

## Web

`GET /healthz` returns `ok`. `GET /api/state` returns the snapshot. `GET /api/stream` sends the snapshot when the hash changes. `GET /api/mcp` returns `{servers, errors}` for this machine and root. POST bodies are at most 65536 bytes. The page is static; it does not embed the project name on the server. Links use `safeHref` and accept only `http://`, `https://`, or a single-slash path.

Recording routes are listed in [the API contract](../spec/03-unified-tracker/contracts/api.md). `serve` runs `tick` every second while a recording is active, and checks for one every 5 seconds when none is.

## Recording

Studio recording is Wave G. The contract is [spec/06-recording/spec.md](../spec/06-recording/spec.md). A recording has three tracks:

- **Audio.** The web page records the studio's master bus with `MediaRecorder` and uploads a chunk every `chunkSec` seconds.
- **State frames.** The server stores the tracker snapshot every `stateEverySec` seconds. These are enough to redraw the board at any moment.
- **Shots.** Optional page images, every `shotEverySec` seconds. The browser asks you to pick a screen or tab first.

Every recording keeps state frames, whichever surface started it. Audio and shots are added only while a dashboard tab is recording. The CLI, TUI (key `R`) and GUI (`record` button) start and stop recordings; only the web page makes sound or takes shots.

Defaults and bounds, kept in `.tracker/recording.json`:

| Key | Default | Bounds |
|---|---|---|
| `maxDurationSec` | 86400 (24 h) | 60 to 604800 (7 d) |
| `maxBytes` | 512 MiB per recording | 1 MiB to 16 GiB |
| `maxTotalBytes` | 4 GiB for all recordings | 1 MiB to 256 GiB |
| `audio` | on | on or off |
| `audioBitrate` | 32000 b/s (24 h is about 346 MB) | 8000 to 256000 |
| `chunkSec` | 10 | 1 to 60 |
| `states` | on | on or off |
| `stateEverySec` | 60 | 5 to 3600 |
| `shots` | off | on or off |
| `shotEverySec` | 60 | 5 to 3600 |
| `shotMaxWidth` | 1280 | 160 to 3840 |
| `shotQuality` | 0.6 | 0.1 to 0.95 |
| `shotMaxBytes` | 1 MiB | 16 KiB to 8 MiB |

The file holds only keys you changed. A missing key takes the default. An invalid file means the defaults are used, and nothing is written. An unknown key or an out-of-bounds value is refused with `bad_config`.

Change the config three ways: `meta-track record config ...`, the config form in the web Studio panel, or edit `.tracker/recording.json` by hand. A recording keeps the config it started with. A change applies to the next recording.

A recording stops itself, and `stopReason` in its `meta.json` says why:

| `stopReason` | Meaning |
|---|---|
| `user` | You stopped it. |
| `max_duration` | It reached `maxDurationSec`. |
| `max_bytes` | The next write would pass `maxBytes`. |
| `max_total` | The next write would pass `maxTotalBytes` for all recordings. |

After a limit, nothing more is written. `record start` is refused with `quota_full` when the bytes already used are at or above `maxTotalBytes`, and with `recording_active` (HTTP 409) when one is running.

Privacy: shots need you to pick a screen or tab in the browser. Pick one that shows nothing private. Recordings stay under `.tracker/recordings/` in the project and are not sent anywhere. They can be large and can hold audio and screen contents, so consider git-ignoring `.tracker/recordings`.
