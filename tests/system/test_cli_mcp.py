"""TC-MCP05 and the `mcp` command: --harness, TRACKER_HARNESS, CLAUDECODE, bad_harness."""

import json
import os
import subprocess
import sys

PYTHON = os.environ.get("PYTHON", sys.executable)


def _run(root, *argv, env=None, drop=("CLAUDECODE", "TRACKER_HARNESS")):
    base = {k: v for k, v in os.environ.items() if k not in drop}
    base = {**base, "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")]),
            "TRACKER_HOST": "box", **(env or {})}
    return subprocess.run([PYTHON, "-m", "metatrack", "--root", str(root), *argv],
                          env=base, capture_output=True, text=True, timeout=60)


def _harness(root, agent):
    r = _run(root, "--json", "show")
    return next(a for a in json.loads(r.stdout)["agents"] if a["id"] == agent)["harness"]


def test_tc_mcp05_harness_stamping(tmp_path):
    assert _run(tmp_path, "init", "P").returncode == 0
    assert _run(tmp_path, "event", "a", "start", "go", "--harness", "cursor").returncode == 0
    assert _harness(tmp_path, "a") == "cursor"
    assert _run(tmp_path, "b", "start", "go", "--harness=gemini").returncode == 0  # shorthand form
    assert _harness(tmp_path, "b") == "gemini"
    assert _run(tmp_path, "event", "c", "start", "go", env={"TRACKER_HARNESS": "grok"}).returncode == 0
    assert _harness(tmp_path, "c") == "grok"
    assert _run(tmp_path, "event", "d", "start", "go", env={"CLAUDECODE": "1"}).returncode == 0
    assert _harness(tmp_path, "d") == "claude"
    # --harness wins over TRACKER_HARNESS, which wins over CLAUDECODE
    assert _run(tmp_path, "event", "e", "start", "go", "--harness", "pi",
                env={"TRACKER_HARNESS": "grok", "CLAUDECODE": "1"}).returncode == 0
    assert _harness(tmp_path, "e") == "pi"
    assert _run(tmp_path, "event", "f", "start", "go").returncode == 0
    assert _harness(tmp_path, "f") is None
    plan = json.loads((tmp_path / ".tracker/plan.json").read_text())
    plan["agents"].append({"id": "t1", "name": "t1", "role": "task", "model": "", "phase": "", "wave": None,
                           "kind": "task", "owns": [], "desc": ""})
    (tmp_path / ".tracker/plan.json").write_text(json.dumps(plan))
    assert _run(tmp_path, "set", "t1", "running", "--harness", "codex").returncode == 0
    assert _harness(tmp_path, "t1") == "codex"


def test_tc_mcp05_bad_harness_writes_nothing(tmp_path):
    assert _run(tmp_path, "init", "P").returncode == 0
    r = _run(tmp_path, "event", "z", "start", "go", "--harness", "bogus")
    assert r.returncode == 1 and "bad_harness" in r.stderr
    r = _run(tmp_path, "event", "z", "start", "go", env={"TRACKER_HARNESS": "bogus"})
    assert r.returncode == 1 and "bad_harness" in r.stderr
    r = _run(tmp_path, "set", "z", "running", "--harness", "bogus")
    assert r.returncode == 1 and "bad_harness" in r.stderr
    assert not (tmp_path / ".tracker" / "events").exists() or list((tmp_path / ".tracker" / "events").iterdir()) == []


def test_link_still_takes_only_transcript_harnesses(tmp_path):
    assert _run(tmp_path, "init", "P").returncode == 0
    r = _run(tmp_path, "link", "a", "--harness", "cursor", "--session", "s1")
    assert r.returncode != 0 and "bad_harness" in r.stderr


def test_mcp_command_lists_and_filters(tmp_path):
    home, root = tmp_path / "home", tmp_path / "proj"
    (home / ".cursor").mkdir(parents=True)
    root.mkdir()
    (home / ".cursor/mcp.json").write_text(json.dumps({"mcpServers": {
        "one": {"command": "/bin/one"}, "two": {"url": "https://h.test/p", "disabled": True}}}))
    (home / ".pi/agent").mkdir(parents=True)
    (home / ".pi/agent/mcp.json").write_text("{bad")
    env = {"TRACKER_MCP_HOME": str(home), "HOME": str(home)}
    r = _run(root, "--json", "mcp", env=env)
    got = json.loads(r.stdout)
    assert [s["name"] for s in got["servers"]] == ["one", "two"]
    assert got["errors"] == [{"harness": "pi", "source": "~/.pi/agent/mcp.json", "code": "bad_config"}]
    r = _run(root, "mcp", env=env)
    assert r.stdout.splitlines() == [
        "cursor user one stdio one", "cursor user two http h.test off",
        "error pi ~/.pi/agent/mcp.json bad_config"]
    r = _run(root, "--json", "mcp", "--harness", "pi", env=env)
    assert json.loads(r.stdout)["servers"] == []
    assert _run(root, "mcp", "--harness", "bogus", env=env).returncode == 1
    assert not (root / ".tracker").exists()  # writes nothing


def test_host_register_includes_mcp(tmp_path):
    home, root = tmp_path / "home", tmp_path / "proj"
    (home / ".cursor").mkdir(parents=True)
    root.mkdir()
    (home / ".cursor/mcp.json").write_text(json.dumps({"mcpServers": {"one": {"command": "one"}}}))
    env = {"TRACKER_MCP_HOME": str(home), "HOME": str(home)}
    assert _run(root, "init", "P", env=env).returncode == 0
    assert _run(root, "host", "register", env=env).returncode == 0
    assert _run(root, "event", "a", "start", "go", "--harness", "cursor", env=env).returncode == 0
    snap = json.loads(_run(root, "--json", "show", env=env).stdout)
    assert [s["name"] for s in snap["hosts"][0]["mcp"]] == ["one"]
    a = snap["agents"][0]
    assert a["mcp"] == {"configured": ["one"], "used": {}}
    assert "mcp: one" in _run(root, "show", env=env).stdout
    assert "mcp:1" in _run(root, "hosts", "--tree", env=env).stdout
