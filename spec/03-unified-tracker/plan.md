# Implementation Plan: Unified meta-track

## 1. Goal

Ship one `metatrack` package that tracks a parallel piece of work from a CLI, a TUI, a desktop window, and a local web page. All four call the same commands and the same on-disk protocol, so a swarm-tracker or gantt-swarm-tracker `.tracker/` directory still loads, and a build-tracker task list imports into that directory.

## 2. Motivation (Measured)

`spec/02-goals.md` does not cite a token count, a failure rate, or a latency target. The observed gap is the split between the three checkouts:

- Two live formats: append-only `.tracker/` (swarm `46ab9b8`, gantt `dda6861`) versus locked `status.json` (build `371bda2`).
- Two default ports, `4780` and `8791`. Build-tracker listens on `0.0.0.0` with no auth.
- Feature holes: build has no checks, phases, or tokens; swarm has no token file and no locked plan rewrite; none of the three has a TUI or a GUI.
- An older gantt-swarm-tracker checkout (`d917f2a`) is behind the alignment commit `dda6861`. This plan aligns to `dda6861`.

Expected: one command (`python -m metatrack`), one tree (`.tracker/`), four surfaces, and `scripts/verify.sh` green on `/usr/bin/python3`.

## 3. Architecture Changes

```
Current:
  agent shell -> track.mjs  -> .tracker/*.jsonl -> node server.mjs -> browser :4780
  agent shell -> track.py   -> status.json      -> serve.py       -> browser :8791
  agent shell -> gantt-track -> .tracker/*      -> serve.mjs      -> browser :4780

Proposed:
  agent shell -\
  TUI ---------+--> metatrack.commands --> Store --> <root>/.tracker/
  GUI ---------+         ^
  HTTP/web ----/         |
                         +-- model.reduce_snapshot --> Snapshot
  CLI / TUI / GUI / web render Snapshot only
```

Nothing in the three upstream repos is modified.

## 4. Contracts & Schemas

Normative detail is in `data-model.md`, `contracts/api.md`, and `adr/001-python-stdlib-core.md`. The seams implementers are not allowed to renegotiate:

- `Store` plus `resolve_artifact(root, rel) -> Path | None`
- Pure `model.reduce_snapshot` / `derive_agent` / `compile_manifest` / `token_summary`
- `commands.init_project`, `record_event`, `set_task`, `record_check`, `set_phase`, `record_tokens`, `import_tasks`, `apply_manifest`, `snapshot`, `agent_events`
- `bindings.BINDINGS` — the only key and button table
- CLI argv and exit codes, HTTP routes and status codes, `frame()` and `layout()`

`Snapshot.hash` ignores `serverTime` only. CLI `--json` and `GET /api/state` therefore match on `hash` after the same command.

## 5. Global Constraints

- Python 3.11+ standard library only. No pip packages, no Node, no npm.
- Verification interpreter: `PYTHON=/usr/bin/python3`. Do not point tests at Homebrew `python3` (3.15 has no `_tkinter` on this machine).
- Do not edit the upstream swarm-tracker, build-tracker, or gantt-swarm-tracker repositories. This repository is the new tracker.
- Do not run `git commit`, `git add`, or `git init`. The orchestrator owns the repository.
- Event logs are append-only. Plan, check, and token files use temp file + `os.replace` under the store lock.
- Default HTTP host is `127.0.0.1`. Non-loopback requires `--host`.
- Artifact serving cannot leave `<root>/out` or `<root>/dist`.
- Identifiers that fail `ID_RE` are rejected, not sanitized into a different filename.
- Messages over 2000 characters are stored truncated and the result sets `truncated: true`.
- Injectable `now`. Library code does not call `datetime.now` except `clock.system_now`.
- Surfaces do not reimplement validation, derived state, pricing, or path checks.
- New helpers stay in this repo (`src/metatrack/`). No sibling-repo writes.
- A half-failed command must leave the previous plan, check, or token file intact.
- `init --force` replaces `plan.json` only. It does not delete events, checks, or tokens.
- Exclusions in `contracts/api.md` are the only allowed surface gaps.

## 6. Pre-Build Exhaustive Test Matrix

Write these tests before the production branch they cover. Expected RED is "assertion fails because the behavior is missing", not an import typo. After the wave, `PYTHON=/usr/bin/python3 scripts/verify.sh` runs every tier.

| ID | Dimension | Scenario & Input | Expected Outcome | Tier | Target |
|---|---|---|---|---|---|
| TC-H01 | Happy | `init_project(..., "Demo", force=False)` | `plan.json` object, project `Demo`, hash stable | unit | `tests/unit/test_commands.py` |
| TC-H02 | Happy | events start, progress 40, note, done | derived `done`, pct 100, note did not stick as state | unit | `tests/unit/test_reduce.py` |
| TC-H03 | Happy | `set_task` running then done | build words `running`, then `done`; one JSONL line each | unit | `tests/unit/test_commands.py` |
| TC-H04 | Happy | `record_check("unit-core","pass","3")` | one check file, group `unit` | unit | `tests/unit/test_commands.py` |
| TC-H05 | Happy | phase `active` then `done` | `startedAt` set once, `endedAt` set on done | unit | `tests/unit/test_commands.py` |
| TC-H06 | Happy | tokens opus input 1_000_000, cache 0, output 0 | `estCostUsd == 15.0`, tier `opus`, window 200000 | unit | `tests/unit/test_tokens.py` |
| TC-H07 | Happy | fixture `tests/fixtures/SWARM.md` | 2 prompt files, plan agents, preamble required | unit | `tests/unit/test_manifest.py` |
| TC-H08 | Happy | import `tasks.example` shape (3 tasks) | kind `task`, ids kept, empty model allowed | unit | `tests/unit/test_commands.py` |
| TC-H09 | Happy | snapshot keys | exact key set in `data-model.md`; hash ignores `serverTime` | unit | `tests/unit/test_reduce.py` |
| TC-H10 | Happy | Fresh root per surface, `TRACKER_NOW` fixed, one `event` | CLI `--json` `snapshotHash` equals `GET /api/state` `hash` | integration | `tests/integration/test_surface_parity.py` |
| TC-H11 | Happy | `frame(snapshot)` | contains each agent id and a `>` on the selected row | unit | `tests/unit/test_tui_frame.py` |
| TC-H12 | Happy | `layout(snapshot)` and Tk widget set | rows match ids; button names equal every `BINDINGS` entry whose `gui.kind` is `button` | unit | `tests/unit/test_gui_layout.py` |
| TC-H13 | Happy | `GET /healthz`, `/`, `/api/state` | body `ok`; HTML is the static file and contains `id="project"` and `function safeHref`; `/api/state` `project` equals the init name | system | `tests/system/test_web.py` |
| TC-H14 | Happy | load `tests/fixtures/existing-tracker/` written in swarm shape | snapshot sees the agent and does not rewrite the jsonl | integration | `tests/integration/test_compat.py` |
| TC-B01 | Boundary | project name `""` and 200-char name | `empty_name` vs success | unit | `tests/unit/test_commands.py` |
| TC-B02 | Boundary | pct `0`, `100`, `null` on progress | stored as given; start null becomes 0; done null becomes 100 | unit | `tests/unit/test_reduce.py` |
| TC-B03 | Boundary | pct `-1`, `101`, `50.5` | `bad_pct` | unit | `tests/unit/test_commands.py` |
| TC-B04 | Boundary | msg length 0, 2000, 2001 | stored; 2001 truncated flag, file line is 2000 chars | unit | `tests/unit/test_commands.py` |
| TC-B05 | Boundary | id length 1, 64, 65, leading `.` | 1 and 64 ok; 65 and `.x` are `bad_id` | unit | `tests/unit/test_model.py` |
| TC-B06 | Boundary | msg `héllo 👋`; id `héllo` | msg kept; id `bad_id` | unit | `tests/unit/test_model.py` |
| TC-B07 | Boundary | import `[]` and one task | `empty_tasks` vs one agent | unit | `tests/unit/test_commands.py` |
| TC-B08 | Boundary | 2001 kept events | `agent_events` returns 2000, the newest | unit | `tests/unit/test_commands.py` |
| TC-B09 | Boundary | 121 events across two agents | `feed` length 120, newest first | unit | `tests/unit/test_reduce.py` |
| TC-N01 | Negative | agent id `../x`, `a/b`, `a\\b`, empty | `bad_id`, no file outside `.tracker/events` | security | `tests/security/test_ids.py` |
| TC-N02 | Negative | check name `..`, `a b` | `bad_id`, nothing written under `checks/` | security | `tests/security/test_ids.py` |
| TC-N03 | Negative | `resolve_artifact(root, ".tracker/plan.json")` and `../.tracker/plan.json` | `None` | security | `tests/security/test_paths.py` |
| TC-N04 | Negative | symlink `out/escape` → file outside root | `None` | security | `tests/security/test_paths.py` |
| TC-N05 | Negative | `GET /files/../.tracker/plan.json` and `GET /files/out/notes.txt` | 404, body has no plan contents | security | `tests/security/test_http_files.py` |
| TC-N06 | Negative | state `pwned`, check status `yes` | `bad_state` / `bad_status`, disk unchanged | unit | `tests/unit/test_commands.py` |
| TC-N11 | Negative | `safe_href("javascript:alert(1)")`, `safe_href("//evil.test")`, `safe_href("https://example.test")`, `set_app` with the javascript URL | `None`, `None`, the https URL, `bad_url`; static HTML contains the verbatim `safeHref` function | unit | `tests/unit/test_model.py` and `tests/system/test_web.py` |
| TC-N12 | Negative | `set_task` with no plan, and `set_task` with an unknown id | `no_plan` and `unknown_task`; no `events/` file created | unit | `tests/unit/test_commands.py` |
| TC-N07 | Negative | jsonl with one truncated line between two good lines | two events kept, file bytes unchanged by read | unit | `tests/unit/test_store.py` |
| TC-N08 | Negative | manifest duplicate id | `duplicate_id`, no prompt files | unit | `tests/unit/test_manifest.py` |
| TC-N09 | Negative | POST `{agent:""}` and a 70_000 byte body | 400 `bad_id`; oversized body 400, no file | system | `tests/system/test_web.py` |
| TC-N10 | Negative | manifest missing `@preamble` | `bad_manifest` | unit | `tests/unit/test_manifest.py` |
| TC-I01 | Idempotency | two identical `record_event` calls | two JSONL lines (events are not idempotent) | unit | `tests/unit/test_store.py` |
| TC-I02 | Concurrency | 20 threads × 10 `append_event` | 200 lines, each line one JSON object | stress | `tests/stress/test_append.py` |
| TC-I03 | Concurrency | 8 threads `set_phase` on two phases | every `plan.json` read during and after is one JSON object; both phases have a legal status | stress | `tests/stress/test_plan_lock.py` |
| TC-I04 | State | `set_task(..., "pending")` after `done` | `cannot_rewind`, jsonl unchanged | unit | `tests/unit/test_commands.py` |
| TC-I05 | Idempotency | check `pass` then `fail` same name | one file, status `fail` | unit | `tests/unit/test_store.py` |
| TC-F01 | Fault | `save_plan` writer raises before `replace` | previous `plan.json` bytes unchanged | torture | `tests/torture/test_store_faults.py` |
| TC-F02 | Fault | temp file left beside plan, then `load_plan` | loads the real plan, ignores the temp | torture | `tests/torture/test_store_faults.py` |
| TC-F03 | Fault | lock file held and fresh | `lock_timeout` within 20s, plan unchanged | torture | `tests/torture/test_store_faults.py` |
| TC-F04 | Fault | event for an id that is not in the plan | snapshot includes `inPlan: false`, role `unplanned` | unit | `tests/unit/test_reduce.py` |
| TC-F05 | Fault | `plan.json` is `{` | `CorruptPlan`, file bytes unchanged | torture | `tests/torture/test_store_faults.py` |
| TC-O01 | Perf | snapshot of 100 agents × 20 events | under 1.0s on this machine, one sample, not a leaderboard | perf | `tests/perf/test_snapshot.py` |
| TC-O02 | Bound | `owns` includes a symlink dir outside root and 5_001 files | loc counts only in-root files, stops at 5_000, does not raise | unit | `tests/unit/test_loc.py` |
| TC-S01 | Security | serve default host | `127.0.0.1` unless `--host` is passed | system | `tests/system/test_cli.py` |
| TC-S02 | Security | CLI and POST both send id `../x` | both `bad_id`, same code, no extra file | integration | `tests/integration/test_surface_parity.py` |
| TC-P01 | Parity | each command in the parity table | CLI `--json` hash equals HTTP hash; TUI `frame` and GUI `layout` contain the same agent ids | integration | `tests/integration/test_surface_parity.py` |
| TC-P02 | Parity | `BINDINGS` shape | every command id has `tui` as a non-empty tuple and `gui.kind` in `button`, `accel`, `listsel` | unit | `tests/unit/test_bindings.py` |
| TC-P03 | Parity | TUI help and GUI widgets | help text contains every TUI key; `widget_commands` equals button and accel names | integration | `tests/integration/test_surface_parity.py` |
| TC-C01 | Compat | `show` after import and `set` done | stdout line starts `<id> done ` | system | `tests/system/test_cli.py` |
| TC-C02 | Compat | `meta-track --init Demo` and `meta-track --check unit-core pass ok` | same files as `init` and `check` | system | `tests/system/test_cli.py` |

Parity command ids for TC-P01: `init`, `event`, `set`, `check`, `phase`, `tokens`, `import_tasks`, `manifest`, `app`. Each id runs on a fresh root with `TRACKER_NOW=2026-12-02T15:00:00.000Z`. CLI argv `plan` is command id `manifest`. `serve`, SSE, and full event history follow the exclusion table. Web `manifest` posts manifest text. The fixture `tests/fixtures/existing-tracker/` contains exactly `.tracker/plan.json` (`project` `Existing`, agent id `api`) and `.tracker/events/api.jsonl` with a `start` line, a non-JSON line, and a `progress` line at pct 10.

## 7. Tasks

File ownership is exclusive. Tasks 2–5 import Task 1, so they are not verified in the same breath as the core. After review:

- Wave A: Task 1, alone, until its verify line passes.
- Wave B: Tasks 2–5 in parallel. Disjoint files.
- Wave C: Task 6, after Wave B imports and each Wave B verify line passes.

Shared scaffold, written by the orchestrator before Wave A (not a subagent): `pyproject.toml`, `bin/meta-track`, `src/metatrack/__init__.py` (only `__version__ = "0.1.0"`, no submodule imports), `scripts/verify.sh`, `.gitignore`, `README.md`, `AGENTS.md`, `input/README.md`, `output/README.md`, `docs/adr/001-python-stdlib-core.md` (copy of the ADR), empty test tier dirs. Subagents do not edit those files. Task 1 writes the fixture files.

### Task 1: Pure model, store, commands, bindings

**Owner:** one subagent. **Model tier:** fast reasoning (`claude-sonnet-5-thinking-high`). Escalate to `claude-opus-5-thinking-high` only if the verify line is still FAIL after one fix cycle.
**Files:** `src/metatrack/errors.py`, `clock.py`, `model.py`, `store.py`, `commands.py`, `bindings.py`, `loc.py`; tests `tests/unit/test_model.py`, `test_reduce.py`, `test_tokens.py`, `test_manifest.py`, `test_commands.py`, `test_store.py`, `test_loc.py`, `test_bindings.py`; `tests/stress/test_append.py`, `test_plan_lock.py`; `tests/torture/test_store_faults.py`; `tests/security/test_ids.py`, `test_paths.py` (path helper only; HTTP case TC-N05 is Task 4); `tests/perf/test_snapshot.py`; `tests/fixtures/SWARM.md`, `tests/fixtures/existing-tracker/**`.
**Produces:** the contract in `contracts/api.md`.
**Consumes:** nothing else in the package.
- [x] Write failing tests TC-H01–H09, TC-B01–B09, TC-N01, TC-N02, TC-N03, TC-N04, TC-N06–N08, TC-N10–N12, TC-I01–I05, TC-F01–F05, TC-O01, TC-O02, TC-P02. TC-N11's HTML half is Task 4. Also load `tests/fixtures/existing-tracker/` in a unit test: derived state `running`, pct 10, two kept events, jsonl bytes unchanged.
- [x] Implement until those tests pass
- [x] Verify: `PYTHON=/usr/bin/python3 scripts/verify.sh --only unit:test_model unit:test_reduce unit:test_tokens unit:test_manifest unit:test_commands unit:test_store unit:test_loc unit:test_bindings stress:test_append stress:test_plan_lock torture:test_store_faults security:test_ids security:test_paths perf:test_snapshot`

### Task 2: CLI adapter

**Owner:** one subagent. **Model tier:** fast (`composer-2.5-fast`). Escalate to `claude-sonnet-5-thinking-high` if argparse aliases or exit codes fail.
**Files:** `src/metatrack/cli.py`, `src/metatrack/__main__.py`; `tests/smoke/test_help.py`; `tests/system/test_cli.py`.
**Produces:** argv in `contracts/api.md`.
**Consumes:** `commands`, `clock.system_now`.
- [x] Write failing tests TC-S01, TC-C01, TC-C02, plus `--help` exit 0 and stderr `meta-track: bad_id:` for id `../x`
- [x] Implement the parser only. Do not re-check derived-state rules; call `commands`.
- [x] Verify: `PYTHON=/usr/bin/python3 scripts/verify.sh --only smoke:test_help system:test_cli`

### Task 3: TUI adapter

**Owner:** one subagent. **Model tier:** fast (`composer-2.5-fast`).
**Files:** `src/metatrack/tui.py`; `tests/unit/test_tui_frame.py`.
**Produces:** `frame`, `apply_key`.
**Consumes:** `Snapshot`, `BINDINGS`, `commands` for `run_tui` only.
- [x] Write failing TC-H11 and a key test: `j` / `k` move the selected index and stop at the ends; `?` toggles help
- [x] Implement. `import curses` lives only inside `run_tui`. The test asserts `"curses" not in sys.modules` after `import metatrack.tui`.
- [x] Verify: `PYTHON=/usr/bin/python3 scripts/verify.sh --only unit:test_tui_frame`

### Task 4: Web adapter and dashboard

**Owner:** one subagent. **Model tier:** standard, security-sensitive I/O (`claude-sonnet-5-thinking-high`).
**Files:** `src/metatrack/web.py`; `src/metatrack/resources/index.html`; `tests/system/test_web.py`; `tests/security/test_http_files.py` for TC-N05.
**Produces:** routes in `contracts/api.md`.
**Consumes:** `commands`, `resolve_artifact`, `clock.system_now`.
- [x] Write failing TC-H13, TC-N05, TC-N09, TC-N11
- [x] Implement. HTML posts the documented JSON. No second path joiner.
- [x] Verify: `PYTHON=/usr/bin/python3 scripts/verify.sh --only system:test_web security:test_http_files`

### Task 5: GUI adapter

**Owner:** one subagent. **Model tier:** fast (`composer-2.5-fast`). Escalate to sonnet if Tk lifecycle is flaky.
**Files:** `src/metatrack/gui.py`; `tests/unit/test_gui_layout.py`.
**Produces:** `layout`, `run_gui`.
**Consumes:** `Snapshot`, `BINDINGS`, `commands`.
- [x] Write failing TC-H12. Open Tk with `withdraw()`, destroy in `finally`. No `mainloop`.
- [x] Implement against `/usr/bin/python3`.
- [x] Verify: `PYTHON=/usr/bin/python3 scripts/verify.sh --only unit:test_gui_layout`

### Task 6: Cross-surface parity (after Tasks 1–5 import)

**Owner:** one subagent. **Model tier:** fast reasoning (`claude-sonnet-5-thinking-high`).
**Files:** `tests/integration/test_surface_parity.py`, `tests/integration/test_compat.py`. No production edits unless a test proves a contract bug; then stop and report it instead of weakening the test.
**Produces:** TC-H10, TC-H14, TC-S02, TC-P01, TC-P03.
- [x] Write the table-driven parity test and the fixture load
- [x] Verify: `PYTHON=/usr/bin/python3 scripts/verify.sh`

Inside a task, tests are written before implementation. Wave B does not start until Wave A's verify line is PASS.

### Wave D: studio, book, sidekick

Specified in `08-studio-book-sidekick.md`. It starts only after Wave C is green. Waves A–C do not add its snapshot keys, bindings, or routes. It brings back the gantt sound studio and project book, adds phase lanes from the snapshot, and replaces Tailon's Vite comment log with an append-only `.tracker/feedback.jsonl` that every surface can read and ack.

## 8. Threat & Failure Model

| Threat / edge case | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Agent id or check name contains `../` | High | High | `validate_id` rejects; security tests TC-N01–N03 |
| Symlink inside `out/` points outside root | Med | High | `resolve_artifact` realpath jail; TC-N04, TC-N05 |
| Two agents rewrite `plan.json` | High | Med | exclusive lock + `os.replace`; TC-I03 |
| Concurrent event append | High | Med | `O_APPEND` one JSON line; bad lines skipped; TC-I02, TC-N07 |
| Crash between temp write and replace | Med | High | readers only open the final name; TC-F01, TC-F02 |
| Stale lock after a kill | Med | Med | break lock older than 30s; a fresh lock times out; TC-F03 |
| Corrupt `plan.json` | Med | High | `CorruptPlan`, file not overwritten; TC-F05 |
| Dashboard bound on a LAN with no auth | High if default is `0.0.0.0` | High | default `127.0.0.1`; help text states there is no auth; TC-S01 |
| POST body used as a path | Med | High | `/api/plan` takes manifest text; `out` must stay under root |
| Clock in tests makes hashes flake | High | Med | `now` is an argument; hash excludes `serverTime` |
| Tk missing on Homebrew Python | High on this host | Med | `PYTHON=/usr/bin/python3`; layout test is pure plus one withdrawn Tk window |
| Pricing table drifts from a future gantt edit | Med | Low | pinned numbers in `test_tokens.py`; table is labeled illustrative |
| Subagents edit the same file | Med | High | ownership table; no git operations |

Accepted risks: no authentication on loopback HTTP; token USD figures are the gantt illustrative table, not an invoice. Shipped after Waves A–C: Wave D (sound studio, project book, phase lanes, sidekick), transcript scraping (Wave E), build topology (Wave F), studio recording and on-demand MP4 export (Wave G, `spec/06-recording/`), MCP awareness (Wave H), Tron palette switcher, and `set pending --force` rewind via `reset` events.

## 9. Verification Plan

```bash
PYTHON=/usr/bin/python3 scripts/verify.sh --quick
PYTHON=/usr/bin/python3 scripts/verify.sh
```

`scripts/verify.sh` prints one line: `PASS <n>/<n> <secs>s` or `FAIL <k>/<n>: <stages> -> target/verify/<stage>/fail.txt`, exit 0 or 1. Tiers: lint (`python -m compileall -q src tests`), smoke, unit, integration, system, perf, stress, torture, security. A skip fails the run. The orchestrator re-runs the full script after Wave C and treats a subagent's "PASS" as a claim until that rerun.

## 10. Model routing for the build

Cursor Task tool, this session. Tiers follow `adaptive-model-routing` and `routing-work-across-harnesses`. Concrete slugs are what this harness lists.

| Work | Tier | Slug | Why |
|---|---|---|---|
| Adversarial plan review | frontier | `claude-opus-5-thinking-high` | Contract review before any code. User asked for the strongest thinking pass and allowed a premium model here. |
| Task 1 core, Task 4 web, Task 6 parity | fast reasoning / standard | `claude-sonnet-5-thinking-high` | Algorithms, TDD, path jail, cross-surface asserts. Not opus: the contract is already written. |
| Tasks 2, 3, 5 | fast | `composer-2.5-fast` | Adapters against frozen signatures. |
| Fix loop if a fast task fails twice | standard | `claude-sonnet-5-thinking-high` | Escalate on failure, not by default. |
| Second failure of a sonnet task | frontier | `claude-opus-5-thinking-high`, or a `claude-ultra` print session if the Task slug errors | User allowed `claude-ultra` / `claude-pro`. Use that only after the in-harness frontier slug fails to launch. |

`claude-pro` is the cheaper Claude Code alias and is not the first choice for this plan. Subagents do not commit. The orchestrator integrates and re-runs `scripts/verify.sh`.

## 11. Review before execution

A frontier subagent reads this folder and returns defects only: contradictions, file-ownership clashes, tests that cannot fail for the right reason, and missing surface rows. The orchestrator edits the plan before spawning Tasks 1–5. No production code lands before that pass.
