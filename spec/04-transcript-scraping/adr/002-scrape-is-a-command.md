# ADR-002: Transcript scraping is a command that writes token samples

**Status:** Proposed · **Date:** 2026-12-03

## Context

gantt-swarm-tracker parses agent transcripts inside `buildState`, so every state request reads files outside the project. This tracker's contract is that `snapshot()` is a pure function of `<root>/.tracker/` and the injected clock. CLI `--json` and `GET /api/state` are compared on the snapshot hash (TC-P01, TC-P04).

## Decision

`meta-track scrape` (and `POST /api/scrape`, TUI `T`, GUI button) reads linked transcripts and writes `tokens/<id>.json` through `Store.write_tokens`. `snapshot()` never opens a transcript. `serve --scrape-every N` runs the same command on a timer and is off by default.

## Consequences

- The hash contract and the parity tests are unchanged. Token numbers are as fresh as the last scrape, not the last request.
- A manual `tokens` sample is protected by `source: "manual"` and is overwritten only with `--force`.
- Transcript paths are jailed to `<root>` or to harness homes taken from the environment. A plan line cannot widen the jail.
- Only counts, a model name, and a timestamp leave a transcript.

## Defense

### Critic

"A command means stale numbers. gantt shows live tokens." `serve --scrape-every 10` gives near-live numbers with one code path. Reading inside `snapshot()` would make two identical `.tracker/` trees hash differently and would put the home directory under every SSE tick. Revisit this if a scrape of a typical session takes over 1 s (TC-TX15 sets the budget).

## Enforced by

`tests/integration/test_scrape_parity.py` (TC-P05), `tests/security/test_transcript_jail.py` (TC-TX07, TC-TX08), `tests/security/test_transcript_privacy.py` (TC-TX06).
