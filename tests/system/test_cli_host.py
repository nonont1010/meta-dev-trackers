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


def test_register_add_tree_rm(tmp_path):
    assert _run(tmp_path, "init", "P").returncode == 0
    assert _run(tmp_path, "host", "add", "aws", "--kind", "cloud", "--label", "AWS").stdout == "aws added cloud\n"
    r = _run(tmp_path, "host", "register", "--parent", "aws", env={"TRACKER_HOST": "box"})
    assert r.returncode == 0 and r.stdout.startswith("box registered "), r.stderr
    assert _run(tmp_path, "event", "api", "start", "go", env={"TRACKER_HOST": "box"}).returncode == 0
    assert _run(tmp_path, "event", "web", "start", "go", env={"TRACKER_HOST": "ghost"}).returncode == 0
    lines = _run(tmp_path, "hosts", "--tree").stdout.splitlines()
    assert lines[0] == "aws cloud unknown other"
    assert lines[1].startswith("  box ") and lines[1].endswith("api(running 0%)")
    assert lines[2] == "ghost unknown unknown other unregistered  web(running 0%)"
    got = json.loads(_run(tmp_path, "--json", "hosts").stdout)
    assert [h["id"] for h in got["hosts"]] == ["aws", "box"]
    assert _run(tmp_path, "host", "rm", "aws").stdout == "aws removed\n"
    lines = _run(tmp_path, "hosts", "--tree").stdout.splitlines()
    assert lines[0].startswith("box ") and " orphan" in lines[0]
    r = _run(tmp_path, "host", "add", "x")
    assert r.returncode == 1 and "bad_host" in r.stderr
    r = _run(tmp_path, "host", "register", "--as", "bad id")
    assert r.returncode == 1 and "bad_id" in r.stderr
