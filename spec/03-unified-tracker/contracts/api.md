# Core contract

Agents implement these signatures exactly. Do not add required parameters. Optional keyword-only arguments may be added only when the signature below already shows them. Every surface imports `metatrack.commands` and `metatrack.bindings`. No surface opens `.tracker` files itself. The web file route calls `resolve_artifact` and then reads bytes; it does not decide whether a path is safe.

Clock values are timezone-aware UTC datetimes. Serialized with `timestr(dt) -> str` as `YYYY-MM-DDTHH:MM:SS.mmmZ`.

## Errors

```python
class TrackerError(Exception):
    code: str          # stable machine code
    message: str

class ValidationError(TrackerError): ...   # bad_id, bad_state, bad_pct, bad_status, bad_url, empty_name, empty_tasks, duplicate_id, bad_manifest, bad_number, body_too_large
class InvalidTransition(TrackerError): ... # cannot_rewind
class NotFound(TrackerError): ...          # unknown_phase, unknown_task, no_plan
class LockTimeout(TrackerError): ...       # lock_timeout
class CorruptPlan(TrackerError): ...       # corrupt_plan
class PathEscape(TrackerError): ...        # path_escape
class StorageError(TrackerError): ...      # io_error  (disk, permission). Never leaves a partial plan/check/token file.
```

`TrackerError.code` is the string above. `str(exc)` equals `message` and does not include a traceback.

## Store

```python
class Store:
    def __init__(self, root: Path, *, lock_wait: float = 15.0, lock_stale: float = 30.0): ...
    @property
    def root(self) -> Path: ...
    def load_plan(self) -> dict | None:
        """None when plan.json is absent. Raises CorruptPlan when the file exists and is not a JSON object. Does not write."""
    def save_plan(self, plan: dict) -> None:
        """Atomic replace under the store lock. Refuses to create the file outside root/.tracker/."""
    def append_event(self, event: dict) -> None:
        """O_APPEND one line. Creates events/ dir. Does not take the plan lock."""
    def read_events(self, agent_id: str) -> list[dict]:
        """Parsed objects only, file order. Missing file → []."""
    def list_event_ids(self) -> list[str]: ...
    def write_check(self, check: dict) -> None: ...
    def read_checks(self) -> list[dict]: ...
    def write_tokens(self, sample: dict) -> None: ...
    def read_tokens(self) -> list[dict]: ...

def resolve_artifact(root: Path, rel: str) -> Path | None:
    """Absolute file path after realpath, or None.
    The realpath must sit inside root/out/shots, root/out/previews, or root/dist.
    Rejects absolute rel, NUL, backslashes, directories, and anything else, including root/out/notes.txt.
    A symlink whose target leaves those three directories returns None."""
```

The lock file is `<root>/.tracker/.lock`. Defaults match build-tracker: stale break after 30 seconds, wait deadline 15 seconds. Tests pass smaller `lock_wait` and `lock_stale`. Lock is an `O_EXCL` file, not `fcntl`.

## Pure functions (`metatrack.model`)

```python
def timestr(dt: datetime) -> str: ...
def parse_time(s: str) -> datetime: ...
def validate_id(value: str, *, field: str) -> str: ...
def new_plan(project: str, now: datetime) -> dict: ...
def derive_agent(events: list[dict]) -> dict:
    """Returns state, pct, lastMsg, lastT, startedAt, endedAt, eventCount."""
def reduce_snapshot(plan: dict | None, events_by_id: dict[str, list[dict]], checks: list[dict], tokens: list[dict], *, now: datetime, gallery: list[dict], artifacts: list[dict], loc_by_id: dict[str, int], root: str) -> dict: ...
def resolve_tier(actual: str, fallback: str) -> str: ...
def token_stats(sample: dict, plan_model: str) -> dict: ...
def token_summary(agents: list[dict]) -> dict: ...
def compile_manifest(text: str, *, root: str, prior: dict | None, phase_overrides: dict[str, str], now: datetime) -> tuple[dict, list[tuple[str, str]]]:
    """Returns (plan, [(relative_posix_path, body), ...]). Paths are docs/swarm/prompts/<id>.md. Raises ValidationError. Does not touch disk."""
def mean_progress(agents: list[dict]) -> float: ...
def canonical_hash(snapshot: dict) -> str:
    """Drops serverTime, hash, and root, then SHA-256 of canonical JSON."""

def safe_href(url: str) -> str | None:
    """Returns url for https://, http://, or a slash that is not //. Otherwise None. Empty string → None."""

def normalize_tasks(raw: object) -> list[dict]:
    """Accept a list or {"tasks": [...]}. Items are dicts {id, title, model?} or sequences (id, title, model?).
    Raises empty_tasks, duplicate_id, or bad_id. This is the only task-list parser."""
```

`MODEL_PRICING` and the context-window rules live next to `resolve_tier` and match `data-model.md`.

## Commands (`metatrack.commands`)

Each command returns a JSON-ready `dict`. Mutators include `snapshotHash` from a fresh `snapshot()` after the write. `now` is required and keyword-only so tests never read the wall clock by accident. CLI/TUI/GUI/web obtain `now` from `metatrack.clock.system_now`.

```python
def init_project(store: Store, name: str, *, force: bool, now: datetime) -> dict:
    """Creates plan.json. Refuses to replace an existing plan unless force. Never deletes events, checks, or tokens.
    Result: {project, path, snapshotHash}."""

def record_event(store: Store, agent_id: str, state: str, pct: int | None, msg: str, *, now: datetime) -> dict:
    """Appends one event. `done` stores pct 100 even when pct is None. `start` stores 0 when pct is None.
    For `progress`, `blocked`, `failed`, and `note`, None is stored as null. A non-null pct must be an int in 0..100 or the error is bad_pct.
    Result: {event, truncated, snapshotHash}."""

def set_task(store: Store, task_id: str, state: str, note: str, *, now: datetime, force: bool = False) -> dict:
    """Build-tracker vocabulary. The id must already be in the plan.
    Missing plan → NotFound no_plan. Unknown id → NotFound unknown_task. Neither writes a file.
    pending → InvalidTransition unless derived state is queued (no new event) or force=True (records `reset`).
    running → record_event start pct 0. done → done pct 100. failed → failed pct null.
    Note is the message. Result: {event|None, snapshotHash}."""

def record_check(store: Store, name: str, status: str, detail: str, *, now: datetime) -> dict: ...

def set_phase(store: Store, phase_id: str, status: str, *, now: datetime) -> dict:
    """Unknown phase → NotFound unknown_phase. active sets startedAt when empty. done sets endedAt and startedAt when empty."""

def record_tokens(store: Store, agent_id: str, input_tokens: int, cache_read: int, output_tokens: int, context_used: int | None, model: str, *, now: datetime) -> dict: ...

def import_tasks(store: Store, raw: object, *, now: datetime) -> dict:
    """Calls normalize_tasks(raw). Merges kind=task agents into the plan. Creates a plan named 'tasks' when none exists. Does not delete existing agents."""

def set_app(store: Store, url: str, label: str, *, now: datetime) -> dict:
    """Empty url clears appUrl and stores label (max 40 characters, else bad_url).
    A non-empty url must pass safe_href or the error is bad_url. Does not accept javascript: URLs.
    Result: {appUrl, appLabel, snapshotHash}."""

def apply_manifest(store: Store, text: str, *, phase_overrides: dict[str, str], now: datetime, out_dir: str = "docs/swarm/prompts") -> dict:
    """compile_manifest + save_plan + write prompt files. out_dir must be a relative path that stays under store.root. Each prompt path is <out_dir>/<id>.md."""

def snapshot(store: Store, *, now: datetime) -> dict: ...

def agent_events(store: Store, agent_id: str, *, limit: int = 2000) -> dict:
    """{id, events}. events are the last `limit` kept events. limit is clamped to 1..2000."""
```

## Bindings (`metatrack.bindings`)

One table. TUI and GUI both read it. Do not declare a second table. Command ids are `quit`, `help`, `refresh`, `init`, `event`, `set`, `check`, `phase`, `tokens`, `import_tasks`, `manifest`, `app`, `move_next`, `move_prev`. Wave D adds `book` (`B`), `studio` (`S`), and `feedback` (`n`). Wave E adds `scrape` (`T`) and `sessions` (`L`), each a GUI button. Wave G adds `record` (`R`), a GUI button that starts or stops a recording (spec/06-recording). Wave F adds `topology` (`H`), a GUI button that opens the `hosts` window (a `ttk.Treeview`, spec/05-build-topology). The table has no tab kind. The CLI word `plan` dispatches to command id `manifest`. There is no command id `plan`.

```python
BINDINGS: dict[str, dict] = {
  "quit": {"tui": ("q",), "gui": {"kind": "accel", "name": "quit", "accel": "<Control-q>"}},
  "help": {"tui": ("?",), "gui": {"kind": "button", "name": "help"}},
  "refresh": {"tui": ("r",), "gui": {"kind": "button", "name": "refresh"}},
  "init": {"tui": ("i",), "gui": {"kind": "button", "name": "init"}},
  "event": {"tui": ("e",), "gui": {"kind": "button", "name": "event"}},
  "set": {"tui": ("b",), "gui": {"kind": "button", "name": "set"}},
  "check": {"tui": ("c",), "gui": {"kind": "button", "name": "check"}},
  "phase": {"tui": ("p",), "gui": {"kind": "button", "name": "phase"}},
  "tokens": {"tui": ("t",), "gui": {"kind": "button", "name": "tokens"}},
  "import_tasks": {"tui": ("m",), "gui": {"kind": "button", "name": "import_tasks"}},
  "manifest": {"tui": ("f",), "gui": {"kind": "button", "name": "manifest"}},
  "app": {"tui": ("u",), "gui": {"kind": "button", "name": "app"}},
  "book": {"tui": ("B",), "gui": {"kind": "button", "name": "book"}},
  "studio": {"tui": ("S",), "gui": {"kind": "button", "name": "studio"}},
  "feedback": {"tui": ("n",), "gui": {"kind": "button", "name": "feedback"}},
  "scrape": {"tui": ("T",), "gui": {"kind": "button", "name": "scrape"}},
  "sessions": {"tui": ("L",), "gui": {"kind": "button", "name": "sessions"}},
  "record": {"tui": ("R",), "gui": {"kind": "button", "name": "record"}},
  "topology": {"tui": ("H",), "gui": {"kind": "button", "name": "topology"}},
  "move_next": {"tui": ("j", "Down"), "gui": {"kind": "listsel", "name": "agents"}},
  "move_prev": {"tui": ("k", "Up"), "gui": {"kind": "listsel", "name": "agents"}},
}
```

`widget_commands` returns the `name` of every gui entry whose `kind` is `button` or `accel`. TC-H12 compares buttons only (`kind == "button"`).

## CLI

Program: `python -m metatrack`. Global options, before or after the subcommand: `--root DIR` (else `TRACKER_ROOT`, else cwd), `--json` (machine result on stdout).

`clock.system_now()` returns the UTC time parsed from `TRACKER_NOW` when that variable is set (`YYYY-MM-DDTHH:MM:SS.mmmZ`), otherwise the wall clock. Parity tests set `TRACKER_NOW`.

Subcommand rule: if argv's first non-option token is in `{init, event, set, check, phase, tokens, show, import-tasks, plan, serve, tui, gui, events, app, --init, --check, --phase, --tokens}`, it is that command. Any other token is the agent-id alias (`AGENT STATE [PCT] MSG...`). An agent whose id is one of those words must be addressed with `event`.

```
meta-track init [NAME] [--force]
meta-track --init [NAME] [--force]          # gantt alias
meta-track AGENT STATE [PCT] MSG...         # alias; not used when AGENT is a subcommand word
meta-track event AGENT STATE [PCT] MSG...
meta-track set ID pending|running|done|failed [NOTE...]
meta-track check NAME pass|fail|running|skip [DETAIL...]
meta-track --check NAME STATUS [DETAIL...]  # alias
meta-track phase ID pending|active|done
meta-track --phase ID STATUS                # alias
meta-track tokens AGENT INPUT CACHE_READ OUTPUT [CONTEXT_USED] [MODEL]
meta-track --tokens AGENT INPUT CACHE_READ OUTPUT [CONTEXT_USED] [MODEL]
meta-track show
meta-track events AGENT
meta-track import-tasks FILE
meta-track plan --manifest FILE [--out REL] [--phase id=status,id=status]
meta-track app URL [LABEL]                  # URL '-' clears appUrl
meta-track serve [--host 127.0.0.1] [--port 4780] [--scrape-every S] [--allow-host NAME]...  # Host header must be loopback, --host, or --allow-host (else 403 bad_host_header)
meta-track tui
meta-track gui
meta-track host                             # Wave F: this machine's facts, writes nothing
meta-track host register [--as ID] [--parent ID] [--label TEXT]
meta-track host add ID --kind cloud|metal|vm|container [--parent ID] [--label TEXT]
meta-track host rm ID
meta-track host scan [--parent ID]          # docker, podman, virsh; 5 s timeout, no shell
meta-track hosts [--tree]
meta-track mcp [--harness H] [--json]       # Wave H: MCP servers on this machine, config files only, writes nothing
meta-track --url URL <command>              # client mode; TRACKER_URL also works
meta-track --allow-insecure-url --url URL <command>
```

Client mode (Wave F, ADR-003): the CLI posts to the routes below instead of writing `.tracker/`. The URL host must be `127.0.0.1`, `::1`, or `localhost`, else `bad_url`. The client uses no proxy, refuses redirects, and caps a response at 64 MiB. It sends `X-Tracker-Host` and `X-Tracker-Remote: 1`. `init`, `plan`, `serve`, `tui`, `gui`, `docs`, `preset`, `recordings`, `host add|rm|scan`, `record config|tick` give `not_remote`. `sessions` lists the local machine's sessions and sends nothing.

Stdout for a successful human `show` is one line per agent: `<id> <buildState> <name> <lastMsg>` (build-tracker `show` shape, with `blocked` preserved). `--json` prints the command result. Errors go to stderr as `meta-track: <code>: <message>` and exit `1` for validation, not-found, and transition; exit `2` for corrupt, lock, io, and path escape. `--help` exits 0.

`serve` default host is `127.0.0.1`, default port `4780`. Binding a non-loopback host requires an explicit `--host`. There is no auth. The help text says so.

## HTTP

Implemented by `metatrack.web.serve(store, host, port, *, poll_interval: float = 1.0) -> int` (actual port). Threading HTTP server. JSON bodies UTF-8, max 65_536 bytes. A larger body is `ValidationError` code `body_too_large` and HTTP 400. The server does not substitute the project name or `appUrl` into `index.html`; that file is static.

| Method and path | Body | Success |
|---|---|---|
| `GET /healthz` | | text `ok` |
| `GET /` | | `src/metatrack/resources/index.html` (path from `web.py`: `Path(__file__).resolve().parent / "resources" / "index.html"`) |
| `GET /api/state` | | snapshot |
| `GET /api/stream` | | SSE: `retry: 2000`, then `event: state` with the snapshot on connect and again whenever `hash` changes (`poll_interval` seconds). `: ping` every 15 s when no state was sent in that window. |
| `GET /api/agent/<id>` | | `agent_events` |
| `POST /api/init` | `{name, force?}` | `init_project` |
| `POST /api/event` | `{agent, state, pct?, msg?, host?}` | `record_event`. `host` falls back to `X-Tracker-Host`. Wave H: `harness` is also accepted (bad value is `bad_harness`). |
| `POST /api/set` | `{id, state, note?, host?, force?}` | `set_task`. `host` falls back to `X-Tracker-Host`. |
| `POST /api/check` | `{name, status, detail?}` | `record_check` |
| `POST /api/phase` | `{id, status}` | `set_phase` |
| `POST /api/tokens` | `{agent, input, cacheRead, output, contextUsed?, model?}` | `record_tokens` |
| `POST /api/import-tasks` | a value `normalize_tasks` accepts | `import_tasks` |
| `POST /api/plan` | `{manifest, out?, phase?}` | command id `manifest`. `manifest` is **text**, not a path. `out` is a relative dir. |
| `POST /api/app` | `{url, label?}` | `set_app`. `url` `""` clears the link. |
| `POST /api/scrape` | `{id?, force?}` | `scrape` (Wave E) |
| `GET /api/scrape/links?id=` | | linked agents, for a remote scrape (Wave F). Each row has the agent id, its link, and its token `source`. |
| `POST /api/scrape/samples` | `{samples, force?}` | `accept_samples`. At most 1000 samples, each `{agent, input, cacheRead, output, ...}` counts only. A bad one is `bad_sample`. Unknown agents are skipped. The manual and unchanged rules match `scrape`. |
| `POST /api/host` | `{host}` | `register_host`. Wave H: the host may carry `mcp`, a list of at most 1024 records; unknown keys are dropped. `remote` and `via` come only from `X-Tracker-Remote` (`ssh-tunnel`), never the body. Same-origin rules apply. |
| `GET /api/mcp` | | `{servers, errors}` from `mcp.discover` for the server's machine and root (Wave H) |
| `GET /api/sessions?here=1` | | `list_sessions` (Wave E) |
| `POST /api/link` | `{id, harness, session}` | `link_session` (Wave E) |
| `GET /api/recordings` | | `recording.list_recordings` (Wave G) |
| `GET /api/recordings/config` | | `read_config` |
| `POST /api/recordings/config` | partial config, or `{reset: true}` | `set_config` |
| `POST /api/recordings/start` | `{label?}` | `start`. 409 `recording_active`, 400 `quota_full`. |
| `POST /api/recordings/stop` | `{id?}` | `stop` |
| `POST /api/recordings/delete` | `{id}` | `delete`. 409 `recording_active` if it is running. |
| `POST /api/recordings/<id>/audio` | raw body, `Content-Type` is the chunk MIME type | `append_audio`. At most 4 MiB, else 413 `body_too_large` without reading the body. |
| `POST /api/recordings/<id>/shot` | raw body, image MIME type | `append_shot`. At most `shotMaxBytes`, else 413. `too_soon` if within half the interval. |
| `GET /api/recordings/<id>` | | `get` |
| `GET /api/recordings/<id>/audio` | | the chunks joined in order, `audio_stream` |
| `GET /api/recordings/<id>/shots/<n>` | | one shot, `shot_path` |
| `GET /api/recordings/<id>/states` | | `read_states` |

Recording routes: every POST goes through the same-origin guard. The raw-body routes are the only ones not capped at 64 KiB. An id containing `..` is 404. A write after a limit returns `{"stopped": true, ...}` and writes nothing. Full rules are in `spec/06-recording/spec.md`.
| `GET /files/<rel>` | | bytes, or 404. `rel` goes through `resolve_artifact`. 403 is not used; escape is 404 so existence outside the jail is not confirmed. |

Error JSON: `{"ok": false, "error": {"code": "...", "message": "..."}}`. Status: 400 validation, 404 not found and path escape, 409 transition, 423 lock, 500 corrupt or io. Success JSON is the command result plus `"ok": true`. `GET /api/state` returns the snapshot itself (no `ok` wrapper), matching swarm.

## TUI

`frame(snapshot: dict, *, selected: int, help_open: bool, panel="", now=None, sessions=None, status="") -> str` is pure. With `now`, each agent line ends with `model.seen_label` (`seen 4m`, plus `quiet`). It includes the project title, every agent id, derived state, pct, and the selected row marker `>`. `help_open` prints every TUI key in `BINDINGS`. `import curses` happens only inside `run_tui`. Importing `metatrack.tui` must not import `curses`. Tests call `frame` and `apply_key(view_state, key) -> view_state`, and assert `"curses" not in sys.modules` after the import.

## GUI

`layout` is pure: `layout(snapshot, now=None)` returns `{title, rows: [{id, state, pct, label, seen}], bindings}`. `run_gui(store)` builds a Tk window, uses `BINDINGS`, and calls `commands`. Tests call `layout` and `widget_commands(root_widget) -> set[str]` after constructing the window with `tk.Tk(); withdraw()` and destroying it. No `mainloop` in tests.

## Web page

`src/metatrack/resources/index.html` is one static file. It fetches same-origin `/api/state`, `/api/stream`, and the POST routes. It shows project, agents (state and pct), phases, checks, token totals, and the feed by writing text into elements that already exist (`id="project"` and the rest). It contains this function verbatim and uses it as the only `href` for `appUrl`:

```javascript
function safeHref(url) {
  if (typeof url !== "string") return "";
  if (url.startsWith("https://") || url.startsWith("http://") || (url.startsWith("/") && !url.startsWith("//"))) return url;
  return "";
}
```

Python `safe_href` uses the same three accept rules, including the rejection of `//`. Gallery images use `<img src="/files/` plus the snapshot's relative path, not a caller-supplied URL. Default theme is one high-contrast dark stylesheet with an optional `data-theme="tron"` palette switcher (`#theme-toggle`). Wave D adds the studio, book, and sidekick dock (`08-studio-book-sidekick.md`). Studio recording and on-demand MP4 export are Wave G (`spec/06-recording/`).

## MCP awareness (Wave H)

Contract: `spec/07-mcp-awareness/spec.md`. Snapshot additions:

- `hosts[].mcp`: list of `{harness, scope, source, name, transport, command, urlHost, enabled}`, possibly `[]`. No other key is stored.
- `agents[].mcp`: `{configured: [names], used: {name: calls}}`. Absent when the agent has neither.
- `agent.harness` may be any of `claude`, `antigravity`, `gemini`, `cursor`, `codex`, `grok`, `pi`, `opencode`. `link --harness` still takes only `antigravity` and `claude`.
- Environment: `TRACKER_HARNESS`, `TRACKER_MCP_HOME`. Never recorded: `args`, `env`, `headers`, `cwd`, tokens, full URLs.

## Surface exclusions

| Capability | Skipped on | Reason |
|---|---|---|
| `serve` | TUI, GUI | Those surfaces are the interactive views. Starting a second listener is CLI-only. |
| MCP tools | all | Not a surface in `spec/02-goals.md`. CLI and HTTP are the automation surfaces. |
| MP4 export, Tron palette switcher | — | Shipped. On-demand MP4 export for stopped recordings is in `spec/06-recording/mp4-export.md` (CLI `record export` and web `GET /api/recordings/<id>/mp4`). The Tron palette switcher is `#theme-toggle` in the web UI. |
| Studio audio | CLI, TUI, GUI | Those surfaces list and save presets and show `mix_from_snapshot`. Only the web page opens an `AudioContext`. |
| Linking from the TUI | TUI | The `L` panel lists sessions read-only. `link` is on the CLI, GUI, and web. Wave E (`spec/04-transcript-scraping/spec.md`). |
| Multipart file upload | web | Import and manifest accept JSON (`tasks`, `manifest` text), not a browser file upload. |
| Image pixels | TUI, GUI | Both list gallery paths from the snapshot. The web page is the only surface that loads pixels, and only through `/files/<path>`. |
| Full event history | TUI, GUI | Those surfaces show `lastMsg` from the snapshot. `meta-track events AGENT` and `GET /api/agent/<id>` return the capped log. |
| SSE `/api/stream` | CLI, TUI, GUI | Those surfaces call `snapshot()` on demand (TUI and GUI also on `refresh` and once a second). Web pushes when `hash` changes. |
