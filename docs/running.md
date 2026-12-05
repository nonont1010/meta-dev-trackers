# Running

[← Docs](README.md)

## Table of contents

- [Prerequisites](#prerequisites)
- [Install](#install)
- [Commands](#commands)
- [Environment](#environment)
- [Exit codes](#exit-codes)
- [Web](#web)

## Prerequisites

Python 3.11 or newer, standard library only. The desktop window needs Tk. On the machine where this was developed, `/usr/bin/python3` has Tk and the `python3` on `PATH` does not. Set `PYTHON` to an interpreter that can `import tkinter` before `meta-track gui`.

No pip packages are required to run the tracker. The test gate uses pytest, which is already installed for `/usr/bin/python3` on that machine. A checkout on another host can use a virtualenv with pytest; that environment is gitignored.

## Install

From a checkout, no install step:

```bash
export PYTHON=/usr/bin/python3   # any Python 3.11+ with Tk if you want the GUI
bin/meta-track --help
```

`bin/meta-track` puts `src` on `PYTHONPATH` and runs `python -m metatrack`. There is no package index release.

## Commands

Global options may appear before or after the command: `--root DIR`, `--json`.

| Command | Effect |
|---|---|
| `init [NAME] [--force]` | Create `.tracker/plan.json`. `--force` replaces the plan only. |
| `event AGENT STATE [PCT] MSG...` | Append one event. States: `start`, `progress`, `done`, `blocked`, `failed`, `note`. |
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
| `serve [--host HOST] [--port PORT] [--scrape-every SECONDS]` | Web UI. Default `127.0.0.1:4780`. `--scrape-every` (at least 5) runs `scrape` in the background. |
| `tui` | Curses UI. |
| `gui` | Tk window. |

Aliases: `--init`, `--check`, `--phase`, `--tokens`.

Help is `meta-track --help`. Putting `--help` after `serve` is parsed as a serve invocation, not as help text.

## Environment

| Variable | Meaning |
|---|---|
| `PYTHON` | Interpreter used by `bin/meta-track`. Default `python3`. |
| `TRACKER_ROOT` | Project directory when `--root` is omitted. |
| `TRACKER_NOW` | Clock override, `YYYY-MM-DDTHH:MM:SS.mmmZ`. Tests set this so hashes match. |
| `TRACKER_HOST` | Host id that `event` and `set` stamp on events. Default: the short hostname, when it is a valid id. |
| `TRACKER_PARENT_HOST` | Parent host for `host register` inside a container or VM. |
| `TRACKER_AGY_HOME` | Antigravity home for `scrape` and `sessions`. Default `~/.gemini/antigravity-cli`. |
| `TRACKER_CLAUDE_HOMES` | Colon-separated Claude Code homes. Default `~/.claude` plus every `~/.claude-*` that has a `projects/` folder. |

## Exit codes

| Code | When |
|---|---|
| 0 | Success, including `--help`. |
| 1 | Validation, not found, or illegal transition. Stderr is `meta-track: <code>: <message>`. |
| 2 | Corrupt plan, lock timeout, storage error, or path escape. |

## Web

`GET /healthz` returns `ok`. `GET /api/state` returns the snapshot. `GET /api/stream` sends the snapshot when the hash changes. POST bodies are at most 65536 bytes. The page is static; it does not embed the project name on the server. Links use `safeHref` and accept only `http://`, `https://`, or a single-slash path.
