"""CLI sessions and link, end to end."""

import json
import os
import subprocess
import sys

PYTHON = os.environ.get("PYTHON", sys.executable)


def _run(root, env, *argv):
    return subprocess.run([PYTHON, "-m", "metatrack", "--root", str(root), *argv],
                          env=env, capture_output=True, text=True, timeout=60)


def test_link_then_sessions(tmp_path):
    claude = tmp_path / "claude"
    root = tmp_path / "proj"
    root.mkdir()
    slug = "".join(c if c.isalnum() else "-" for c in str(root))
    (claude / "projects" / slug).mkdir(parents=True)
    (claude / "projects" / slug / "s1.jsonl").write_text(json.dumps({"cwd": str(root), "sessionId": "s1"}) + "\n")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")]),
           "TRACKER_NOW": "2026-12-04T00:00:00.000Z", "TRACKER_CLAUDE_HOMES": str(claude),
           "TRACKER_AGY_HOME": str(tmp_path / "agy")}
    assert _run(root, env, "init", "P").returncode == 0
    assert _run(root, env, "event", "api", "start", "go").returncode == 0
    plan = json.loads((root / ".tracker" / "plan.json").read_text())
    plan["agents"] = [{"id": "api"}]
    (root / ".tracker" / "plan.json").write_text(json.dumps(plan))

    r = _run(root, env, "sessions", "--here")
    assert r.returncode == 0, r.stderr
    assert "claude s1" in r.stdout and str(root) in r.stdout

    r = _run(root, env, "--json", "link", "api", "--harness", "claude", "--session", "s1")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["agent"]["session"] == "s1"

    r = _run(root, env, "link", "api", "--harness", "claude")
    assert r.returncode != 0 and "bad_id" in r.stderr


def test_scrape_prints_without_json(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")]),
           "TRACKER_CLAUDE_HOMES": str(tmp_path / "c"), "TRACKER_AGY_HOME": str(tmp_path / "a")}
    assert _run(root, env, "init", "P").returncode == 0
    plan = json.loads((root / ".tracker" / "plan.json").read_text())
    plan["agents"] = [{"id": "api"}]
    (root / ".tracker" / "plan.json").write_text(json.dumps(plan))
    r = _run(root, env, "scrape")
    assert r.returncode == 0 and r.stdout.strip() == "api skipped no_link"


def test_scrape_every_below_minimum_is_refused(tmp_path):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")])}
    for bad in ("4", "0", "x", "-5"):
        r = _run(tmp_path, env, "serve", "--port", "0", "--scrape-every", bad)
        assert r.returncode != 0 and "bad_number" in (r.stdout + r.stderr), bad
