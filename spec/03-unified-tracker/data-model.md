# Data model

Compatible with swarm-tracker `PROTOCOL.md` (`46ab9b8`) and gantt-swarm-tracker `PROTOCOL.md` (`dda6861`). Extra files are ignored by those older servers. Build-tracker `status.json` is an import source only.

## Tree

```
<root>/.tracker/
  plan.json
  events/<agentId>.jsonl
  checks/<name>.json
  tokens/<agentId>.json
  hosts/<hostId>.json       # Wave F: one record per host; see spec/05-build-topology
  recording.json            # Wave G: only changed recording limits; missing keys take defaults
  recordings/<id>/          # Wave G: meta.json, audio/NNNNNN.<ext>, shots/NNNNNN.<ext>, states.jsonl
  loc-history.json          # tolerated if an older server wrote it; this milestone does not append to it
```

`resolve_artifact` may return a file only when its realpath is inside `<root>/out/shots`, `<root>/out/previews`, or `<root>/dist`. A file in any other directory, including `<root>/out/notes.txt`, is `None`. `<root>/docs/swarm/prompts/<id>.md` is where manifest compilation writes prompts (paths must stay under `<root>`).

Wave G recordings: `<id>` is `rec-YYYYMMDD-HHMMSS` (UTC). Keys, bounds and the `meta.json` shape are in `spec/06-recording/spec.md`. Older servers ignore these paths. They can be large and private; ignore `.tracker/recordings` in git.

## Identifiers

`ID_RE = ^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$`

Agent ids, phase ids, and check names must match `ID_RE` or the command raises `ValidationError` code `bad_id`. Sanitizing a hostile id and writing it under a different name is not allowed. On-disk names are the id plus a fixed suffix (`.jsonl` / `.json`).

## Enums

| Name | Values |
|---|---|
| `EventState` | `start`, `progress`, `done`, `blocked`, `failed`, `note` |
| `DerivedState` | `queued`, `running`, `done`, `blocked`, `failed` |
| `CheckStatus` | `pass`, `fail`, `running`, `skip` |
| `PhaseStatus` | `pending`, `active`, `done` |
| `BuildState` | `pending`, `running`, `done`, `failed` |
| `ItemKind` | `agent`, `task` |

## plan.json

```json
{
  "project": "My Project",
  "tagline": "",
  "startedAt": "2026-12-02T00:00:00.000Z",
  "appUrl": "",
  "appLabel": "",
  "targets": [["core", "Core"]],
  "phases": [{"id": "p1", "name": "Build", "status": "active", "startedAt": null, "endedAt": null}],
  "agents": [{
    "id": "api", "name": "REST API", "role": "backend", "model": "sonnet",
    "phase": "p1", "wave": 1, "kind": "agent", "owns": ["src/"], "desc": ""
  }]
}
```

Agents may also carry a transcript link (Wave E): `harness` (`antigravity` or `claude`) with `session`, or the older `transcript` (a path relative to the root) or `conversationId` (Antigravity). `link` writes `harness` and `session` and removes the other two.

Wave F: agents may carry `host` (a host id, where the agent is meant to run) and `target` (a platform tuple such as `linux-aarch64`). Events may carry `host`. The CLI fills it from `TRACKER_HOST` or the short hostname. The server fills `host` from `X-Tracker-Host` when a client-mode event has none. Host records are in `hosts/<id>.json` (see `spec/05-build-topology/spec.md`).

Unknown keys on plan, phase, and agent objects are preserved on save (`extras: dict` round-trips). `kind` defaults to `agent` when missing so old plans load. `wave` defaults to `null`.

## events/<id>.jsonl

One JSON object per line, append-only:

```json
{"t":"2026-12-02T00:00:00.000Z","agent":"api","state":"progress","pct":40,"msg":"routes landed"}
```

`t` is UTC `YYYY-MM-DDTHH:MM:SS.mmmZ` from the injected clock. `pct` is an int 0–100 or `null`. `msg` longer than 2000 characters is stored truncated to 2000 and the command result sets `truncated: true`. A line that is not a JSON object is skipped. A `state` outside `EventState` is skipped on read (treated as absent) and rejected on write.

## Derived agent state (swarm rules)

Walk events in order, skipping lines that do not parse.

- No kept events → `queued`, pct `null`.
- `note` does not change state or pct.
- `start` → `running`; pct becomes the event pct, or `0` when pct is null.
- `progress` → `running`; pct updates when the event pct is not null.
- `done` → `done`, pct forced to `100`.
- `blocked` → `blocked`; pct updates when not null.
- `failed` → `failed`; pct updates when not null.
- `reset` → `queued`, pct `null`, `startedAt` `null`, `endedAt` `null` (clears note-only `running`).
- Only notes → `running`, pct `null`.
- `lastMsg` / `lastT` come from the last kept event, including notes.
- `startedAt` is the timestamp of the first `start`. `endedAt` is the timestamp of the latest `done`, `blocked`, or `failed`.

`build_state` for `show` and build-tracker import:

| Derived | Printed build word |
|---|---|
| `queued` | `pending` |
| `running` | `running` |
| `done` | `done` |
| `failed` | `failed` |
| `blocked` | `blocked` |

`set` looks up `task_id` in the plan. Missing plan → `NotFound` code `no_plan`. Unknown id → `NotFound` code `unknown_task`. No event is written in either case. `record_event` still accepts an id that is not in the plan (swarm unplanned agents).

`set PENDING` is allowed when derived state is `queued` (no event written) or with `force=True` / `--force`, which appends a `reset` event so the task derives back to `queued`. Otherwise it raises `InvalidTransition` code `cannot_rewind`.

`appUrl` is rendered as a link only when `safe_href` accepts it: `https://`, `http://`, or a single `/` that is not `//`. Any other value is kept in the snapshot and is not used as an `href`.

## checks/<name>.json

```json
{"name":"unit-core","status":"pass","detail":"212 tests","t":"2026-12-02T00:00:00.000Z"}
```

Last write wins. Group label is the substring before the first `-`, or the whole name when there is no `-`.

## tokens/<id>.json

Last write wins. Matches `gantt-track --tokens`:

```json
{"agent":"api","input":1200,"cacheRead":3000,"output":450,"contextUsed":4200,"model":"claude-opus-4","t":"..."}
```

Counts are integers `>= 0`. When `contextUsed` is omitted, store `input + cacheRead`.

Wave E adds `source`: `"manual"` from `tokens`, `"transcript"` from `scrape`. A sample without it reads as manual. `scrape` never replaces a manual sample unless forced. A transcript sample also has `turns`, `contextPeak`, and `lastAt` (the last turn's time). Only counts, the model name, and times are stored, never transcript text. A remote `scrape` parses the transcript on the remote machine and posts only these counts (`POST /api/scrape/samples`, at most 1000 per post).

### Pricing table (illustrative list prices, not a bill)

USD per 1,000,000 tokens. Non-Claude tiers:

| tier | in | cache | out |
|---|---|---|---|
| pro | 1.25 | 0.3125 | 10.00 |
| flash_lite | 0.10 | 0.025 | 0.40 |
| flash | 0.30 | 0.075 | 2.50 |
| gpt_oss | 0.15 | 0.0375 | 0.60 |

Claude tiers (shared tracker pricing spec, 2026-11-03; `cache` is the cache-read price):

| tier | in | cache | out |
|---|---|---|---|
| sonnet-5-5, sonnet-5 | 2.00 | 0.10 | 10.00 |
| opus-5-5 | 4.00 | 0.20 | 20.00 |
| opus-5, opus-4-6, opus-4-7, opus-4-8 | 5.00 | 0.50 | 25.00 |
| fable-5-2, mythos-5-2 | 8.00 | 0.20 | 40.00 |
| fable-5, fable-5-1 | 10.00 | 1.00 | 50.00 |
| sonnet-4-6 | 3.00 | 0.30 | 15.00 |
| haiku-5-5 | 0.10 | 0.01 | 0.50 |
| haiku-4-5 | 1.00 | 0.10 | 5.00 |
| opus-4-1, opus-4, opus-3 | 15.00 | 1.50 | 75.00 |
| sonnet-4-5, sonnet-4, sonnet-3-7, sonnet-3-5 | 3.00 | 0.30 | 15.00 |
| haiku-3-5 | 0.80 | 0.08 | 4.00 |
| haiku-3 | 0.25 | 0.03 | 1.25 |

`resolve_tier(actual, fallback)` checks actual then fallback, lowercase: `gpt-oss` / `gpt_oss` → `gpt_oss`. Then a Claude id resolves by family and version: drop `[...]` (e.g. `[1m]`), `@...`, a Bedrock `-vN:M` suffix, provider prefixes up to the last `.` or `/`, a leading `claude-`, and a trailing `-YYYYMMDD`; accept `family-M[-m]` and legacy `M[-m]-family`. A bare family label is the current generation (`sonnet` → `sonnet-5-5`, `opus` → `opus-5-5`, `haiku` → `haiku-5-5`, `fable` → `fable-5-2`, `mythos` → `mythos-5-2`). Use the exact row. A version with no row is priced as that family's newest row (the same as the bare label) and the sample gets `priceUnverified: true`; exact rows and bare labels get `false`. A value containing `claude` with no known family moves on to the fallback; if nothing resolves the tier is `null` and `estCostUsd` is `null`. Otherwise first match of `pro` or `neon`, `flash_lite` / `flash-lite` / `lite`, `flash`. Else `flash`.

Context window: Claude ids get 1000000 when the family is fable/mythos, the major version is ≥ 5, opus/sonnet ≥ 4.6, or a bare label; other Claude ids (haiku-4-5 and older) and unparseable `claude` ids get 200000. 128000 when the key matches `gpt-oss` / `gpt_oss`; otherwise 1000000.

A token file may carry `cacheWrite` (gantt format) or a raw `cache_creation_input_tokens`; `input` includes those cache writes. `estCostUsd = round((max(0, input - cacheWrite) * in + cacheWrite * in * mult + cacheRead * cache + output * out) / 1e6, 4)` using the tier rates. `mult` is 2.0 (1-hour cache TTL, what Claude Code uses) or 1.25 when `TRACKER_CACHE_TTL=5m`. `cacheHitPct = round(100 * cacheRead / (input + cacheRead), 1)` or `0` when the denominator is 0.

`tokenSummary` keys: `totals`, `byModel`, `byTask`, `byPhase`, `byRole`. Each row has `input`, `cacheRead`, `output`, `total`, `estCostUsd`. `totals` also has `cacheHitPct` and `priceUnverifiedCount` (agents whose sample has `priceUnverified: true`; the web UI then appends "unverified price" to the cost). A row that includes an unpriced sample also has `costUnknown: true`; its `estCostUsd` sums only the priced samples. Task key is the agent id. Phase and role come from the plan (`unplanned` / `unknown` when missing).

## Snapshot

`snapshot()` returns a dict with exactly these keys:

`serverTime`, `hash`, `project`, `tagline`, `startedAt`, `appUrl`, `appLabel`, `targets`, `phases`, `agents`, `counts`, `progress`, `feed`, `checks`, `gallery`, `artifacts`, `tokenSummary`, `hasPlan`, `root`.

`hash` is SHA-256 hex of canonical JSON (`sort_keys=True`, separators `(',', ':')`, UTF-8) of that object after dropping `serverTime`, `hash`, and `root`. Those three keys are not part of the hashed bytes, so two directories with the same tracker files and the same clock produce the same hash.

`agents[]` fields: `id`, `name`, `role`, `model`, `phase`, `wave`, `kind`, `desc`, `owns`, `inPlan`, `state`, `buildState`, `pct`, `lastMsg`, `lastT`, `startedAt`, `endedAt`, `eventCount`, `loc`, `tokens`, `lastSeen`, `host`, `moved`. `host` is the host of the last kept event that has one, else the plan's `host`. `moved` is true when both exist and differ. The snapshot also has `hosts`: each record plus `agents` (ids) and `lastSeen`. `lastSeen` is the later of `lastT` and the token sample's `lastAt`. `model.is_quiet(agent, now)` is a display hint (running, nothing seen for 15 minutes), not a state.

Agents with events but no plan row are included with `inPlan: false`, `role: "unplanned"`, `kind: "agent"`. Plan rows with no events stay, `state: "queued"`.

`counts` is `{queued, running, done, blocked, failed}` over `agents`. `progress` is the arithmetic mean of per-agent pct where null counts as `0`, rounded to one decimal. Empty agent list → `0.0`.

`feed` is the newest 120 kept events. Sort key, descending: `(t, agent, source_line_index)`. `source_line_index` is the zero-based index in that agent's file. `checks` is every check file. `gallery` is images (`.png .jpg .jpeg .gif .webp`) under `out/shots` and `out/previews`, relative posix paths, max 100, newest mtime first. `artifacts` is files under `dist/`, same cap. Both lists are `{path, name, size, mtime}` and never include a path that fails `resolve_artifact`.

`loc` is the number of newline-terminated-or-not lines in files under that agent's `owns` entries that stay inside `root`. A trailing `/` is a prefix directory. Symlinks are not followed. Skip files larger than 1_048_576 bytes. Stop the walk at 5_000 files. Unreadable files are skipped, not fatal.

## Manifest (`SWARM.md`)

Same grammar as `swarm-plan.mjs`:

- Split on lines matching `^## `.
- A section whose heading starts with `@` is special.
- `## @preamble` is required.
- `## @meta` lines `key: value` set `project`, `tagline`, `appUrl`, and `appLabel` when those keys are present. `appUrl` is stored as given; `safe_href` decides whether a surface may link it.
- `## @role:<role>` bodies are appended to matching agents.
- Other headings are `id | model | phase | role | Name`. The body must start with `owns: a, b`. Remaining text is the task.
- Placeholders `{{id}} {{name}} {{model}} {{owns}} {{root}}` are replaced. `{{owns}}` is backtick-wrapped comma-separated.
- Duplicate ids raise `ValidationError` code `duplicate_id`.
- Phases: keep prior plan phases; `--phase id=status` overrides. If the prior plan has no phases, derive one per distinct agent phase id, status `pending` unless overridden.
- Prior agents whose ids are not in the manifest are kept.

## Build-tracker import

`tasks.json` is a list, or `{"tasks":[...]}`, of `{"id","title","model"?}` or `[id, title, model]`. Empty list → `ValidationError` code `empty_tasks`. Duplicate id → `duplicate_id`. Each row becomes an agent with `kind: "task"`, `name` = title, `model` default `""`, `role` = `task`, `phase` = `""`.
