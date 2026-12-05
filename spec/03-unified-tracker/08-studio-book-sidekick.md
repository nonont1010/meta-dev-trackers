# Wave D: sound studio, project book, sidekick

Wave A/B/C keep the signatures they already have. This file adds commands. Do not implement it until those waves pass `scripts/verify.sh`.

## What we are keeping

From gantt-swarm-tracker `dda6861`:

- The sound studio in `dashboard/sound-studio.js`: 22 scales, 6 episodes, a 4-channel mix, presets in `.tracker/sound-presets.json`.
- The project book in `dashboard/handbook.js`: markdown under the project, opened with `B`, indexed by `/api/docs`.
- Phase lanes as data the snapshot already has (phase id, agent, state, pct). Not the animated SVG chart.

From Tailon's feedback plugin (`web/feedback-plugin.js`, `web/src/main.js`):

- A form on the page you are looking at.
- `POST` appends one JSON line. `GET` returns the recent lines.
- Agents read that file and change the UI.

## Improvements

### Sound studio

Gantt's `POST /api/sound-presets` replaces the whole preset list when the body contains `presets`. A stale tab wipes mixes saved by another tab. Episodes name a scale, and nothing checks that the scale exists. The audio graph is started from the page, so a load can try to play before a gesture. The mix is derived by reading the DOM, so the TUI and the GUI cannot show the same mix.

Changes:

- Presets are upsert by `name`, plus an explicit delete. Builtin episodes are not stored and cannot be deleted. Cap 100 user presets.
- Preset schema is fixed: `name` (1..80 chars, no newlines), `episode`, `scale`, `root`, `octave` (1..7), `tempo` (40..200), `mix` with `melody`, `bubbles`, `magnetosphere`, `drone` each in 0..1, `reactivity` in 0..1. Other keys are dropped.
- The six episode `scale` values must exist in the 22-scale table. That is a unit test.
- `play_allowed(reduced_motion, gestured) -> bool` is false when reduced motion is set or the user has not gestured. The page stays silent until then. The Python function is the contract; `studio.js` must contain the same condition.
- The mix numbers come from the snapshot, not the DOM: `running` count scales melody, `blocked` scales drone, a new `failed` count triggers one hit, mean `progress` maps tempo from 48 to 160. `mix_from_snapshot(snapshot) -> {melody, bubbles, magnetosphere, drone, tempo}` is pure and shared. The web is the only surface that opens an `AudioContext`. CLI, TUI, and GUI list and save presets and show the mix line.

### Project book

Gantt lists only `README.md`, `PROTOCOL.md`, `PLAYBOOK.md`, and one level of `docs/*.md`. `docs/adr/001.md` never appears. Its link sanitizer unescapes entities and allows `mailto:`. A forbidden doc returns 403, which confirms the path was recognized. The `?` help overlay is a second copy of the key list.

Changes:

- `list_docs` returns `README.md` when it exists, and every `*.md` whose realpath is inside `<root>/docs`. Cap 200 files and 1 MiB each. Larger files are omitted from the index, not truncated into a half page.
- Each index row includes at most 20 headings (`#` through `###`) so search does not fetch every file.
- `read_doc(rel)` returns `{path, title, content}`. An escape, a non-markdown suffix, or a symlink that leaves the jail is `NotFound` (`not_found`), and HTTP uses 404. No 403.
- Rendered links go through `safe_href` only. Raw HTML in the markdown is shown as text.
- The Tracker shelf is generated from `BINDINGS` and the command list. `?` prints that shelf. There is no hand-written second key table.
- CLI: `meta-track docs` prints the index. `meta-track docs REL` prints the markdown. Agents can read the book without a browser.

### Sidekick

Tailon writes `web/feedback/inbox.jsonl` through a Vite plugin. The lines have `at` and `text` only. `GET` parses every line with no catch, so one bad line fails the list. Nothing records that an agent has handled a comment. The page polls every 2 seconds. Comments sit in the UI tree, so a swarm watching `.tracker/` does not see them. Only that Vite server has the form.

Changes:

- The log is `<root>/.tracker/feedback.jsonl`, append-only, same skip-bad-line rule as events.
- A comment is `{id, op:"open", at, text, target, surface, viewport}`. An ack is a later line `{id, op:"ack", at}`. The file is never rewritten. Derived status is the last op for that id.
- `text` is 1..2000 characters. Empty or longer is `ValidationError` `bad_text`. `target` is optional, max 200. `surface` is `web`, `cli`, `tui`, or `gui`. `viewport` is optional and matches `^[0-9]{2,5}x[0-9]{2,5}$`.
- `list_feedback` returns the newest 50 derived records. `open` is the default filter for `meta-track feedback`.
- A new comment changes the snapshot hash. The existing SSE stream delivers it. The page does not poll on a timer.
- `plan.json` may include `previewOrigins`: a list of `http://127.0.0.1:<port>` or `http://[::1]:<port>` only. Other entries are ignored. `POST /api/feedback` from one of those origins is allowed, with `Access-Control-Allow-Origin` set to that exact origin. A LAN host, a wildcard, or a missing `Origin` on a cross-origin request is 403 `bad_origin`. Same-origin dashboard posts need no entry.
- The tracker serves `/sidekick.js`. A preview page includes it and posts `{text, target, viewport}`. The dashboard embeds the same dock, labeled "Tell the agents".
- Agents run `meta-track feedback` and `meta-track feedback ack ID`. Ack of an unknown id is `NotFound` `unknown_feedback`.

### Phase lanes

`lanes(snapshot) -> [{id, name, status, agents:[{id, state, pct}]}]` groups agents by `phase`. Agents with no phase land in a row id `unassigned`. The web draws one row per phase. This is not the gantt SVG, the video recorder, or the theme switcher.

## Still out

| Feature | Reason |
|---|---|
| MP4 recorder, Chrome, ffmpeg | Needs extra binaries, so it stays out. Wave G adds binary-free recording (audio, state frames, optional page snapshots): `spec/06-recording/spec.md`. |
| Tron palette switcher | Skin. One high-contrast theme stays. |
| Antigravity session database | Reads `~/.gemini/.../conversation_summaries.db`. Harness-specific. |
| Transcript token scrape | Same reason as before. Manual `tokens` stays. |
| Audio on the TUI and GUI | No `AudioContext` there. They show the mix line and edit presets. |

## Commands

```python
def play_allowed(reduced_motion: bool, gestured: bool) -> bool: ...
def mix_from_snapshot(snapshot: dict) -> dict: ...
def list_presets(store: Store) -> dict: ...          # {presets, episodes}
def save_preset(store: Store, preset: dict, *, now: datetime) -> dict: ...
def delete_preset(store: Store, name: str, *, now: datetime) -> dict: ...

def list_docs(store: Store) -> dict: ...             # {docs: [{path, title, headings, size}]}
def read_doc(store: Store, rel: str) -> dict: ...

def add_feedback(store: Store, text: str, *, target: str, surface: str, viewport: str, now: datetime) -> dict: ...
def list_feedback(store: Store, *, status: str | None = None, limit: int = 50) -> dict: ...
def ack_feedback(store: Store, feedback_id: str, *, now: datetime) -> dict: ...

def lanes(snapshot: dict) -> list[dict]: ...
```

`snapshot()` gains `feedback` (newest 50 derived records) and `studio` (`{mix, presetCount}`). Those keys are part of the hash. Wave A snapshots do not have them; Wave D adds them in one change with the tests below.

New bindings, added to the existing table, not a second table:

| id | tui | gui |
|---|---|---|
| `book` | `B` | button `book` |
| `studio` | `S` | button `studio` |
| `feedback` | `n` | button `feedback` |

## HTTP

| Method and path | Body | Success |
|---|---|---|
| `GET /api/docs` | | `list_docs` |
| `GET /api/docs/<rel>` | | `read_doc`. 404 on escape. |
| `GET /api/sound-presets` | | `list_presets` |
| `POST /api/sound-presets` | `{preset}` or `{delete: name}` | `save_preset` or `delete_preset`. A `presets` array is `bad_preset` (no full replace). |
| `GET /api/feedback` | | `list_feedback` |
| `POST /api/feedback` | `{text, target?, viewport?}` | `add_feedback` with `surface:"web"` |
| `POST /api/feedback/ack` | `{id}` | `ack_feedback` |
| `GET /sidekick.js` | | the snippet |
| `GET /studio.js` | | the studio module |

## CLI

```
meta-track docs [REL]
meta-track preset list
meta-track preset save --name NAME --episode ID [--scale ID]
meta-track preset delete NAME
meta-track feedback [--status open|ack]
meta-track feedback ack ID
meta-track feedback add TEXT [--target SEL]
```

## Tests

| ID | Scenario | Expected | Tier |
|---|---|---|---|
| TC-SND01 | the six episodes | each `scale` is in the 22-scale table | unit |
| TC-SND02 | save A, save B, save A again | two presets, A's fields updated, B still there | unit |
| TC-SND03 | delete a builtin episode name | `bad_preset`, file unchanged | unit |
| TC-SND04 | `play_allowed(True, True)` and `play_allowed(False, False)` | both false; `play_allowed(False, True)` true | unit |
| TC-SND05 | snapshot with 2 running, 1 blocked | `mix_from_snapshot` melody > drone, tempo inside 48..160 | unit |
| TC-DOC01 | `docs/adr/001.md` plus `README.md` | both in the index, headings included | unit |
| TC-DOC02 | `docs/../../pyproject.toml` and `%2e%2e` | `not_found`, response body has no pyproject text | security |
| TC-DOC03 | markdown `[x](javascript:alert(1))` | rendered text has no `href="javascript:` | unit |
| TC-FB01 | add then list | record `open`, snapshot hash changes | unit |
| TC-FB02 | text `""` and 2001 chars | `bad_text`, no new line | unit |
| TC-FB03 | ack | two JSON lines, derived status `ack` | unit |
| TC-FB04 | a non-JSON line between two comments | both comments returned, file bytes unchanged by the read | unit |
| TC-FB05 | 60 comments | list length 50, the newest | unit |
| TC-FB06 | origin `http://127.0.0.1:5173` listed; `http://10.0.0.8:5173` not | first POST 200, second 403 `bad_origin` | security |
| TC-LANE01 | two phases and one agent with no phase | `lanes` has the phase rows plus `unassigned` | unit |
| TC-P04 | CLI `feedback add` and `POST /api/feedback` | same snapshot hash under `TRACKER_NOW` | integration |

## Files (when Wave D runs)

One writer each. None of these are Wave A/B/C files except the extensions called out.

- `src/metatrack/studio.py`, `src/metatrack/docs.py`, `src/metatrack/feedback.py` — new. Commands re-export the functions above.
- `src/metatrack/resources/studio.js`, `sidekick.js` — new. `index.html` gains the dock, the book, and the lane section. That edit waits until the Wave B web file exists.
- `tests/unit/test_studio.py`, `test_docs.py`, `test_feedback.py`, `test_lanes.py`
- `tests/security/test_docs_paths.py`, `test_feedback_origin.py`
- `tests/integration/test_feedback_parity.py`

`model.lanes` and the two new snapshot keys land in the same change as `test_lanes.py`, after Wave A's reduce tests are already green.
