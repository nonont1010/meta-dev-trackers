# Getting started

[← Back to Project README](../../README.md) · [Manual](README.md)

## Table of contents

- [Prerequisites](#prerequisites)
- [Bootstrap](#bootstrap)
- [First run](#first-run)

## Prerequisites

Python 3.11 or newer. The GUI needs Tk. Nothing is installed from a package index.

## Bootstrap

`bin/meta-track` runs the source tree in place. To get a `meta-track` command on your `PATH` instead, run `uv tool install .` in the checkout; see [running](../running.md#install).

```bash
git clone https://github.com/nonont1010/meta-dev-trackers.git
cd meta-dev-trackers
export PYTHON=/usr/bin/python3
bin/meta-track --help
PYTHON=/usr/bin/python3 scripts/verify.sh --quick
```

## First run

```bash
bin/meta-track --root /path/to/project init "Demo"
bin/meta-track --root /path/to/project api start "reading the contract"
bin/meta-track --root /path/to/project show
```

`show` prints `api running api reading the contract`. Then open a surface: `tui`, `gui`, or `serve`.
