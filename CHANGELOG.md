# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.4.0] - 2026-12-24

### Added

- `set pending --force` rewind for started tasks (`commands.set_task(..., force=True)`, CLI `meta-track set ID pending [NOTE...] --force`, and `POST /api/set` `{force: true}`), appending a `reset` event so derived state returns to `queued`. Unforced `set pending` still raises `cannot_rewind`.
- Tron palette switcher in the web UI (`#theme-toggle`, `data-theme="tron"`), persisted in `localStorage`.

### Changed

- Synced `spec/03-unified-tracker/` docs (`tasks.md`, `plan.md`, `contracts/api.md`, `data-model.md`) with shipped waves and features.

## [0.3.0] - 2026-12-23

### Added

- On-demand MP4 export for stopped Studio recordings (`meta-track record export ID [--out PATH] [--source auto|shots|states] [--force]`), using an optional `ffmpeg` binary on `PATH` and a pure-Python 1280×720 PPM frame renderer with zero Python runtime dependencies.
- `GET /api/recordings/<id>/mp4` streaming endpoint and `Export MP4` download link on stopped recordings in the Studio web UI.
- Remote client download support (`meta-track --url ... record export`).

## [0.2.0] - 2026-12-15

### Added

- Installable package with a `meta-track` command: `uv tool install .`,
  `pipx install .` or `pip install .` from a checkout.

## [0.1.0] - 2026-12-14

First release. `metatrack` needs Python 3.11 or later, has no runtime
dependencies, and runs from a checkout with `bin/meta-track`.

### Added

- One tracker for parallel work, with a CLI, a TUI, a Tk window and a web page
  that call the same commands and write one `.tracker/` directory.
- Agent events, plan phases, checks and feedback comments. The on-disk layout is
  compatible with swarm and gantt `.tracker/` directories, and build-tracker task
  files can be imported.
- A web page with a sound studio, a project book, phase lanes and a sidekick dock.
- Studio recording of audio, state frames and optional page snapshots, with
  length and size limits.
- Token counts scraped from Claude Code and Antigravity transcripts, with
  estimated cost. The figures come from a built-in rate table and are not an
  invoice.
- Session listing and linking for those two harnesses, and a last-seen time for
  each agent.
- Host detection and registration, a container and VM inventory, and a tree
  showing which host each agent runs on.
- Reporting from agents on other machines through an SSH tunnel.
- A list of the MCP servers configured for eight coding harnesses, and which ones
  Claude agents call.

### Security

- The web server has no login and binds to `127.0.0.1:4780` unless you pass
  `--host`.
- Cross-origin POSTs are refused on write routes, apart from the feedback routes'
  `previewOrigins` allowlist.
- Requests whose `Host` header does not name the tracker are refused.
- The MCP listing does not record server args, env, headers or full URLs.

[0.4.0]: https://github.com/nonont1010/meta-dev-trackers/releases/tag/v0.4.0
[0.3.0]: https://github.com/nonont1010/meta-dev-trackers/releases/tag/v0.3.0
[0.2.0]: https://github.com/nonont1010/meta-dev-trackers/releases/tag/v0.2.0
[0.1.0]: https://github.com/nonont1010/meta-dev-trackers/releases/tag/v0.1.0
