# Wave E: transcript scraping

Waves A–D keep their signatures. This file adds commands. Do not implement it until `scripts/verify.sh` passes on the Wave D tree.

## What we are keeping

From gantt-swarm-tracker `dda6861` (`bin/serve.mjs`):

- A plan agent (and the plan `coordinator`) may name its transcript: `transcript` (a path) or `conversationId` (an Antigravity brain id). The tracker sums `input_tokens`, `cache_read_tokens`, and `output_tokens` from that JSONL, keeps the last `model`, counts turns, and tracks the current and peak context (`input + cacheRead` of one turn).
- A manual `tokens` sample beats a transcript for the same agent.
- The Antigravity sessions list reads `~/.gemini/antigravity-cli/conversation_summaries.db` read-only.

## What gantt gets wrong

- It parses transcripts inside `buildState`, on every request and SSE tick. The state then depends on files outside the project, so two runs with the same `.tracker/` tree give different answers. In this tracker that would break the snapshot hash contract (CLI `--json` and `GET /api/state` must match).
- `transcript` is `resolve(ROOT, item.transcript)` with no jail. A plan line `"transcript": "/etc/shadow"` makes the server open that file. Only numbers come back, but the open and the timing still leak.
- It reads Antigravity only. Claude Code transcripts (`~/.claude*/projects/<slug>/<sessionId>.jsonl`) have a different shape and are not read.
- The sessions list shells out to `python3 -c` from Node, with a 150-row cap and a swallowed error. A missing or locked DB looks the same as an empty one.
- It shows nothing about when an agent last did anything. An agent that has stopped sending events looks exactly like one that has stopped working.

## Design

Scraping is a **command that writes**, not a read inside `snapshot()`. `scrape` reads transcripts, then writes `tokens/<id>.json` through the same `Store.write_tokens` path as `meta-track tokens`. `snapshot()` stays a pure function of `.tracker/`, and the hash contract does not change. See `adr/002-scrape-is-a-command.md`.

### Linking an agent to a transcript

Plan agent and `coordinator` objects gain three optional keys. They already round-trip as `extras`; this wave reads them.

| Key | Meaning |
|---|---|
| `harness` | `antigravity` or `claude`. Required when `session` is set. |
| `session` | Antigravity conversation id or Claude `sessionId`. Must match `^[A-Za-z0-9._-]{1,128}$`. |
| `transcript` | A path relative to `<root>`. Used instead of `harness` + `session`. Absolute paths and `..` are rejected. |

gantt's `conversationId` is read as `session` with `harness: antigravity`, so existing gantt plans keep working.

Resolution, done by `resolve_transcript(root, agent, *, homes) -> Path | None`:

- `transcript`: its realpath must sit under `<root>`. An absolute path, a `..` part, a backslash, or a NUL raises `PathEscape` `outside_jail`.
- `antigravity`: `<agyHome>/brain/<session>/.system_generated/logs/transcript.jsonl`.
- `claude`: the first match of `<claudeHome>/projects/*/<session>.jsonl` across each configured Claude home, in order.
- The realpath of any harness file must sit under that harness home. A symlink that leaves it raises `PathEscape` `outside_jail`.
- A malformed `session` raises `ValidationError` `bad_session`. A `session` without a known `harness` raises `bad_harness`. No link, or a missing file, returns `None`. Lookup uses `stat` and `realpath` only and never opens a file.

`homes` comes from the environment, not from the plan, so a plan line cannot widen the jail:

| Env | Default |
|---|---|
| `TRACKER_AGY_HOME` | `~/.gemini/antigravity-cli` |
| `TRACKER_CLAUDE_HOMES` | `~/.claude` plus every `~/.claude-*` directory that has a `projects/` folder, joined with `:` |

### Parsing

Two pure parsers, both taking an iterator of lines and returning `{input, cacheRead, output, turns, contextUsed, contextPeak, model, lastAt}`:

- `parse_antigravity(lines)`: a line counts when it has an integer `input_tokens`, `cache_read_tokens`, or `output_tokens`. Deduplicate by `step_index` and keep the last one. `model` is the last non-empty `model`. `lastAt` is the last `created_at`.
- `parse_claude(lines)`: a line counts when `type == "assistant"` and `message.usage` is an object. Claude Code writes the same usage on every content-block line of one message. A measured transcript had 1545 usage lines for 939 messages, so summing every line over-counts by 65%. Deduplicate by `message.id` and keep the last line. `input` is `input_tokens + cache_creation_input_tokens`, `cacheRead` is `cache_read_input_tokens`, and `output` is `output_tokens`. A message whose `model` is `<synthetic>` is not a turn and is not counted. `model` is the last other `message.model`. `lastAt` is the last `timestamp`.

Common rules:

- A line that is not a JSON object is skipped. A negative, non-integer, or boolean count is read as 0.
- A line longer than 8 MiB is skipped without parsing it. `read_lines(path)` reads in 1 MiB chunks, so a long line is never held whole.
- `contextUsed` is the last turn's `input + cacheRead`. `contextPeak` is the largest such value.
- The parsers return counts, a model name, and a timestamp. **No message text, tool input, path, or title is returned or written.** That is a test (TC-TX06).

Folding `cache_creation_input_tokens` into `input` prices cache writes at the input rate. That is slightly low for Anthropic's 1.25× write rate. It is accepted, because the pricing table is labelled illustrative and has no cache-write column.

### Writing

The token sample gains optional keys. Older readers ignore them.

```json
{"agent":"api","input":1200,"cacheRead":3000,"output":450,"contextUsed":4200,
 "contextPeak":5100,"turns":12,"model":"claude-sonnet-5-5","lastAt":"2026-12-03T18:02:11.000Z",
 "source":"transcript","t":"..."}
```

- `meta-track tokens` writes `source: "manual"`. A sample with no `source` counts as manual.
- `scrape` does not overwrite a manual sample unless `force=True`. The skipped id is listed in the result as `{"id", "reason":"manual"}`.
- `scrape` writes only when the parsed numbers differ from the stored sample, so a scrape with nothing new leaves the hash unchanged.
- A `transcript` path with no `harness` is sniffed: Claude lines carry `sessionId` or a `message` object, and Antigravity lines carry `step_index`.
- `commands.scrape` takes `homes=None` and then reads `homes_from_env(os.environ)`. That is what the CLI and HTTP use.
- The snapshot's `agents[].tokens` gains `source`, `turns`, `contextPeak`, and `lastAt`.
- `lastAt` is normalized to the tracker's `YYYY-MM-DDTHH:MM:SS.mmmZ`. An unparseable timestamp is dropped, not stored raw.

### Last seen

`agents[]` in the snapshot gains `lastSeen`: the later of `lastT` (events) and the token sample's `lastAt`. With no scrape, `lastSeen == lastT`. The web, TUI, and GUI show it beside the state. A `running` agent whose `lastSeen` is more than 15 minutes before `now` is shown as `quiet`. `quiet` is a display hint only, not a `DerivedState`. Derived state still comes from events, and scraping never writes an event.

### Session discovery

`list_sessions(*, homes, root, limit=50) -> {sessions:[...], errors:[...]}` lists recent sessions so a person can link them without opening a database:

- Antigravity: `sqlite3` (stdlib) with `file:<db>?mode=ro`, a 2 s timeout, and the same columns gantt selects. Return `harness`, `session`, `title`, `updatedAt`, `active`, `parent`, and `workspace`.
- Claude: one row per `<claudeHome>/projects/*/*.jsonl`, sorted by mtime. Read the first 64 KiB only, for `cwd` and `sessionId`. Return `harness`, `session`, `updatedAt` (mtime), `workspace` (`cwd`), and `title: ""`. Claude has no summary title, and the first user message is not read.
- `--here` keeps only sessions whose `workspace` realpath equals `<root>` or is under it.
- A missing home is an empty list. A home that exists but fails to read adds `{harness, code}` to `errors` (`db_locked`, `db_unreadable`, `dir_unreadable`). The error is not hidden.

- Antigravity `updatedAt` comes from SQLite datetimes with nanoseconds, cut to microseconds before parsing. Rows whose id fails the session regex are dropped. The DB timeout is `transcripts.DB_TIMEOUT`.
- Claude rows have `active: null` and `parent: ""`. With `--here`, a project dir is opened only when its name starts with the root path slug (every non-alphanumeric character becomes `-`, as Claude names them). The `cwd` check then confirms the match.
- `limit` is clamped to 1..500. The CLI prints `updatedAt harness session [active] workspace title` and writes errors to stderr.

`link_session(store, agent_id, harness, session, *, now)` sets `harness` and `session` on the plan agent and removes `transcript`. It reuses the plan lock and `os.replace`. An unknown agent is `NotFound` `unknown_agent`.

## Still out

| Feature | Reason |
|---|---|
| Deriving `start`/`done` from transcripts | A transcript says a model ran, not that a task finished. Events stay the only source of state. |
| Scraping inside `snapshot()` or on every SSE tick | Breaks the hash contract. `serve --scrape-every` runs the command instead. |
| Subagent transcripts (`<session>/subagents/*.jsonl`) | Link them as separate agents with `transcript`. No automatic roll-up. |
| Codex, Gemini CLI, Cursor transcripts | Add a parser later. The `harness` enum is the extension point. |
| Showing transcript text anywhere | Privacy. The tracker stores counts only. |
| MP4 recorder, palette switcher | Unchanged from Wave D. |

## Commands

```python
def resolve_transcript(root: Path, agent: dict, *, homes: Homes) -> Path | None: ...
def parse_antigravity(lines: Iterable[str]) -> dict: ...
def parse_claude(lines: Iterable[str]) -> dict: ...
def read_lines(path: Path) -> Iterator[str]: ...
def scrape(store: Store, *, agent_id: str | None = None, force: bool = False,
           homes: Homes, now: datetime) -> dict: ...
    # {written:[id], unchanged:[id], skipped:[{id, reason}], snapshotHash}
    # reason: manual | no_link | not_found | outside_jail | bad_link | too_large
    # Plan agents only. The plan `coordinator` has no snapshot row yet, so it is not scraped.
def list_sessions(*, homes: Homes, root: Path, here: bool = False, limit: int = 50) -> dict: ...
def link_session(store: Store, agent_id: str, harness: str, session: str, *, now: datetime) -> dict: ...
def homes_from_env(environ: Mapping[str, str]) -> Homes: ...
```

`Homes` is a frozen dataclass `(agy: Path, claude: tuple[Path, ...])`. Tests build it directly and never touch the real `~/.gemini` or `~/.claude*`.

A transcript over 512 MiB is skipped as `too_large`. Files are read as a stream, line by line, and never loaded whole.

New bindings, added to the existing table:

| id | tui | gui |
|---|---|---|
| `scrape` | `T` | button `scrape` |
| `sessions` | `L` | button `sessions` |

## HTTP

| Method and path | Body | Success |
|---|---|---|
| `POST /api/scrape` | `{id?, force?}` | `scrape` |
| `GET /api/sessions?here=1` | | `list_sessions` |
| `POST /api/link` | `{id, harness, session}` | `link_session` |

Same-origin only. `previewOrigins` from Wave D does **not** apply to these routes. A POST to `/api/scrape` or `/api/link` with an `Origin` that is not `http(s)://<Host>` is 403 `bad_origin`. A request with no `Origin` (CLI, curl) is allowed. The same rule now covers every POST route except `/api/feedback` and `/api/feedback/ack`, which keep the `previewOrigins` allowlist. Before this, the other write routes ignored `Origin`, so any web page could POST `text/plain` to a loopback tracker.

## CLI

```
meta-track scrape [ID] [--force]
meta-track sessions [--here] [--json]
meta-track link ID --harness antigravity|claude --session SESSION
meta-track serve --scrape-every SECONDS     # default off; minimum 5
```

## Tests

All fixtures are synthetic JSONL under `tests/fixtures/transcripts/`. No test reads a real home directory.

| ID | Scenario | Expected | Tier |
|---|---|---|---|
| TC-TX01 | Antigravity fixture, 3 token lines, a non-JSON line, one repeated `step_index` | sums of the 3 distinct steps; turns 3; last model | unit |
| TC-TX02 | Claude fixture, one message split over 4 lines with the same `message.id` | counted once; `input` includes `cache_creation_input_tokens` | unit |
| TC-TX03 | Claude line with `model: "<synthetic>"` after a real model | `model` is the real one | unit |
| TC-TX04 | negative, float, `true` counts | read as 0, no exception | unit |
| TC-TX05 | `contextPeak` across turns 100, 900, 300 | `contextUsed` 300, `contextPeak` 900 | unit |
| TC-TX06 | fixture whose text fields hold the string `SECRET-CANARY` | the canary is not in the tokens file, the snapshot, CLI output, or `/api/state` | security |
| TC-TX07 | `transcript: "../outside.jsonl"`, `"/etc/passwd"`, and a symlink under root that points outside | `outside_jail`; no file outside root is opened (patched `open` records paths) | security |
| TC-TX08 | `session: "../../x"` | `bad_session`, nothing read | security |
| TC-TX09 | manual sample exists, scrape without and with `force` | skipped `manual`; then written with `source: transcript` | unit |
| TC-TX10 | scrape twice with no transcript change | second result `unchanged`, hash equal, tokens file mtime unchanged | unit |
| TC-TX11 | gantt plan with `conversationId` | resolved as Antigravity | unit |
| TC-TX12 | running agent, `lastAt` 20 min before `now`, `lastT` 30 min before | `lastSeen` = `lastAt`; shown `quiet` | unit |
| TC-TX13 | fixture SQLite DB with 3 rows, one with workspace under root | `list_sessions(here=True)` returns 1 | unit |
| TC-TX14 | DB path is a directory, or the DB is locked by another connection | `errors` has `db_unreadable` / `db_locked`, `sessions` is `[]` | torture |
| TC-TX15 | 200 MB synthetic transcript, 8 KiB lines (~25k turns) | `scrape` under 10 s, RSS growth under 64 MiB | perf |
| TC-TX16 | line of 9 MiB | skipped, later lines still counted | stress |
| TC-TX17 | `link` then `scrape` | plan has `harness`/`session`, no `transcript`; tokens written | unit |
| TC-P05 | CLI `scrape` and `POST /api/scrape` on the same fixture | same snapshot hash under `TRACKER_NOW` | integration |
| TC-TX18 | `POST /api/link` with `Origin` in `previewOrigins` | 403 `bad_origin` | security |

## Files (when Wave E runs)

One writer each.

- `src/metatrack/transcripts.py`: new. Holds `Homes`, `homes_from_env`, `resolve_transcript`, both parsers, `scrape`, `list_sessions`, and `link_session`. `commands` re-exports them.
- `src/metatrack/model.py`: `lastSeen` in `reduce_snapshot`. `quiet` is a pure helper `is_quiet(agent, now) -> bool`.
- `src/metatrack/commands.py`: `record_tokens` writes `source: "manual"`.
- `cli.py`, `tui.py`, `gui.py`, `web.py`, `bindings.py`, `resources/index.html`: the surface additions above.
- `tests/unit/test_transcripts.py`, `tests/security/test_transcript_jail.py`, `tests/security/test_transcript_privacy.py`, `tests/torture/test_sessions_db.py`, `tests/perf/test_scrape.py`, `tests/stress/test_long_lines.py`, `tests/integration/test_scrape_parity.py`
- `tests/fixtures/transcripts/{agy,claude}/…` and `tests/fixtures/transcripts/sessions.db`. The DB is built by a fixture script, not committed as a binary.
- Docs: `docs/running.md` (commands), `docs/usermanual/03-surfaces.md` (keys), `data-model.md` (token keys, plan keys, `lastSeen`), `contracts/api.md` (exclusion table row removed).

## Order

1. Parsers and `resolve_transcript` with TC-TX01–08 and TC-TX16. These are pure, apart from the jail test.
2. `scrape`, the `source` field, and `lastSeen`, with TC-TX09–12, TC-TX15, and TC-P05.
3. `list_sessions` and `link_session`, with TC-TX13, TC-TX14, TC-TX17, and TC-TX18.
4. Surfaces and docs. Full `scripts/verify.sh`. Built: `T` and `L`, GUI buttons, the web Transcripts section with per-session Link, `seen` labels (`model.seen_label`) on all three, `serve --scrape-every`, and `tests/security/test_transcript_privacy.py` (TC-TX06 end to end). The TUI sessions panel is read-only; linking there is left to the other surfaces.

Steps 1–3 are one owner (`transcripts.py`). Step 4 can split by surface once step 3 is green.
