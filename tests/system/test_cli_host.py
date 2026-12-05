"""meta-track host: detected facts, read-only."""

import json
import os
import subprocess
import sys

PYTHON = os.environ.get("PYTHON", sys.executable)


def _run(root, *argv, env=None):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")]), **(env or {})}
    return subprocess.run([PYTHON, "-m", "metatrack", "--root", str(root), *argv],
                          env=env, capture_output=True, text=True, timeout=60)


def test_host_prints_facts_and_writes_nothing(tmp_path):
    r = _run(tmp_path, "--json", "host", env={"TRACKER_HOST": "ci-runner"})
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert got["id"] == "ci-runner"
    assert got["host"]["arch"] and got["host"]["os"] and got["host"]["kind"]
    r = _run(tmp_path, "host")
    assert r.returncode == 0 and r.stdout.splitlines()[1].startswith("kind ")
    assert list(tmp_path.iterdir()) == []


def test_host_unknown_subcommand(tmp_path):
    r = _run(tmp_path, "host", "bogus")
    assert r.returncode == 1 and "bad_command" in r.stderr
