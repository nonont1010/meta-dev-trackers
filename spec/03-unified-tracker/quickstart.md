# Quickstart

After `PYTHON=/usr/bin/python3 scripts/verify.sh` prints `PASS`:

```bash
export PYTHON=/usr/bin/python3
export PYTHONPATH=src
cd /path/to/your-project
$PYTHON -m metatrack --root . init "My Project"
$PYTHON -m metatrack --root . api start "reading the contract"
$PYTHON -m metatrack --root . api progress 40 "routes landed"
$PYTHON -m metatrack --root . check unit-core pass "ok"
$PYTHON -m metatrack --root . show
$PYTHON -m metatrack --root . serve          # http://127.0.0.1:4780/
$PYTHON -m metatrack --root . tui
$PYTHON -m metatrack --root . gui
```

`bin/meta-track` is the same entry and honors `PYTHON`.

Import a build-tracker task file:

```bash
$PYTHON -m metatrack --root . import-tasks tasks.json
$PYTHON -m metatrack --root . set T1 running "started"
$PYTHON -m metatrack --root . show
```

Compile a swarm manifest:

```bash
$PYTHON -m metatrack --root . plan --manifest docs/swarm/SWARM.md
```

The dashboard binds to loopback unless `--host` is set. There is no authentication.
