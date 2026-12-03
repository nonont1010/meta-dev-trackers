# Research — unified tracker

Measured against local checkouts on 2026-12-02. No runtime benchmark was run; the justification is the protocol split below, not a token or latency figure. `spec/02-goals.md` states the outcome and does not include a number.

| Repo | HEAD | Runtime | Surfaces today | On-disk |
|---|---|---|---|---|---|
| [swarm-tracker](https://github.com/bsommers/swarm-tracker) | `46ab9b8` | Node 18, zero deps | CLI `track.mjs` / `swarm-plan.mjs`, web dashboard `:4780` | `.tracker/plan.json`, `events/<id>.jsonl`, `checks/<name>.json` |
| [build-tracker](https://github.com/bsommers/build-tracker) | `371bda2` | Python stdlib | CLI `track.py`, web `serve.py` `:8791` on `0.0.0.0`, no auth | `status.json` rewritten under `.status.lock` |
| [gantt-swarm-tracker](https://github.com/bsommers/gantt-swarm-tracker) | `dda6861` | Node, zero runtime deps | CLI `gantt-track` / `gantt-tracker` / `gantt-record`, web `:4780` | swarm layout plus `.tracker/tokens/<id>.json`, phases, targets, recording |

An older gantt-swarm-tracker clone at `d917f2a` (README has no token section) is not the alignment target. Alignment target is `dda6861`.

## What each one has that the others lack

- **Swarm:** manifest `SWARM.md` → prompt files + `plan.json`; SSE `/api/stream`; `?poll`; gallery and `dist/` artifacts; derived agent state rules in `PROTOCOL.md`.
- **Build:** task list (`pending|running|done|failed`), atomic locked rewrite, `show`, concurrent agents. No checks, phases, tokens, or event log. Default bind is all interfaces.
- **Gantt:** swarm protocol plus phase timestamps, `--tokens`, token summary (by model / task / phase / role / totals), target matrix, path-jailed `/files`, Gantt, themes, sound studio, MP4 recorder. CLI and web only.

None of the three has a TUI or a desktop GUI.

## Stack decision

See `adr/001-python-stdlib-core.md`. Short version: one Python 3.11+ stdlib core, four adapters. Interpreter for verification on this machine is `/usr/bin/python3` (3.14, Tk works). `python3` on `PATH` is Homebrew 3.15 and raises `Unsupported platform` importing `_tkinter`.

## Rejected

- **Do nothing / shell out to all three.** Two ports, two file formats, surfaces keep drifting.
- **Node core.** Matches swarm and gantt, but build-tracker's lock is Python, and a desktop window needs another runtime. Tk is already on `/usr/bin/python3`.
- **Rust core plus a JS UI.** Strong binary, four surfaces would still split languages, and this milestone has to land in parallel now.
- **Third-party TUI/GUI kits (Textual, Qt).** New runtime dependencies. Curses and Tk are in the stdlib of the pinned interpreter.
