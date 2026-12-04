# Checks, tokens, and manifests

[← Back to Project README](../../README.md) · [Manual](README.md)

## Table of contents

- [Checks](#checks)
- [Tokens](#tokens)
- [Manifests](#manifests)

## Checks

```bash
bin/meta-track --root . check unit-core pass "212 tests"
bin/meta-track --root . --check unit-core pass "212 tests"
```

The second form is the gantt alias. The file is `.tracker/checks/unit-core.json`. A later write replaces it. The group label is the text before the first `-` (`unit`).

## Tokens

```bash
bin/meta-track --root . tokens api 1200 3000 450 4200 claude-opus-4
```

Counts are integers ≥ 0. The snapshot rolls them up by model, task, phase, and role. Cost uses the illustrative list-price table in `spec/03-unified-tracker/data-model.md`. Claude model ids resolve by family and version (`claude-opus-4-6`, `claude-sonnet-5-5[1m]`, `us.anthropic.claude-opus-4-6-v1:0`); a bare `sonnet`/`opus`/`haiku`/`fable` means the current generation. One million `claude-opus-4-6` input tokens estimates 5.00 USD. A Claude version with no row in the table is priced as its family's newest model and the cost is marked "unverified price". An unrecognised Claude id shows no cost rather than a made-up one. That number is for display, not billing.

A token file written in the gantt format may also carry `cacheWrite` (or `cache_creation_input_tokens`); `input` includes those tokens. Cache writes cost the input price times 2.0 (1-hour cache TTL, the Claude Code default). Set `TRACKER_CACHE_TTL=5m` to use 1.25 instead; `1h` or unset keeps 2.0.

## Manifests

`plan --manifest` reads a `SWARM.md` file. Required: `## @preamble`. Optional: `## @meta` with `project`, `tagline`, `appUrl`, `appLabel`. Agent sections:

```markdown
## api | sonnet | p1 | backend | REST API
owns: src/api/
Ship the routes.
```

The command writes `docs/swarm/prompts/<id>.md` unless `--out` names another relative directory. That directory must stay inside the project root. A duplicate agent id exits 1 with `duplicate_id` and writes no prompts.
