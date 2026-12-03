# Evidence

[← Docs](README.md)

This file records one local run. It is not a live counter. Re-run the command to see the current line.

Command:

```bash
PYTHON=/usr/bin/python3 scripts/verify.sh
```

Result on 2026-12-03, from the checkout that this commit publishes:

```text
PASS 24/24 12s
```

That run included lint, smoke (help and the Pages link check), unit, integration, system, perf, stress, torture, and security.

Documented CLI examples in [how-to.md](how-to.md) were executed against `python -m metatrack` in a temporary directory. `show` printed `api running api routes landed` and, after import and `set`, `T1 done Implement parser landed`.
