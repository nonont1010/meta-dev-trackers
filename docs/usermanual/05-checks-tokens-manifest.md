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

Counts are integers ≥ 0. The snapshot rolls them up by model, task, phase, and role. Cost uses the pinned illustrative table. One million opus input tokens estimates 15.00 USD. That number is for display, not billing.

## Manifests

`plan --manifest` reads a `SWARM.md` file. Required: `## @preamble`. Optional: `## @meta` with `project`, `tagline`, `appUrl`, `appLabel`. Agent sections:

```markdown
## api | sonnet | p1 | backend | REST API
owns: src/api/
Ship the routes.
```

The command writes `docs/swarm/prompts/<id>.md` unless `--out` names another relative directory. That directory must stay inside the project root. A duplicate agent id exits 1 with `duplicate_id` and writes no prompts.
