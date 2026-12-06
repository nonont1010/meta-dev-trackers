"""TC-MCP08 (client mode host register) and TC-MCP09 (the same `mcp:` text on every surface)."""

import http.client
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from metatrack import commands, gui, mcp, model, tui
from metatrack import web as metatrack_web
from metatrack.store import Store

FIXED_NOW = "2026-12-02T15:00:00.000Z"
NOW = datetime(2026, 12, 2, 15, 0, 0, tzinfo=timezone.utc)
PYTHON = os.environ.get("PYTHON", sys.executable)


def _env(home, **extra):
    base = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "TRACKER_HARNESS", "TRACKER_URL")}
    return {**base, "PYTHONPATH": os.pathsep.join([str(Path("src").resolve()), os.environ.get("PYTHONPATH", "")]),
            "TRACKER_NOW": FIXED_NOW, "TRACKER_HOST": "rem-host", "TRACKER_MCP_HOME": str(home),
            "HOME": str(home), **extra}


def _cli(root, env, *argv):
    return subprocess.run([PYTHON, "-m", "metatrack", "--root", str(root), *argv], env=env,
                          capture_output=True, text=True, timeout=60)


def _post(port, path, payload, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    body = json.dumps(payload).encode()
    conn.request("POST", path, body=body, headers={"Content-Type": "application/json",
                                                     "Content-Length": str(len(body)), **(headers or {})})
    r = conn.getresponse()
    out = (r.status, json.loads(r.read()))
    conn.close()
    return out


def _home(tmp_path):
    home = tmp_path / "home"
    (home / ".cursor").mkdir(parents=True)
    (home / ".claude.json").write_text(json.dumps({"mcpServers": {"codegraph": {"command": "codegraph"}}}))
    (home / ".cursor/mcp.json").write_text(json.dumps({"mcpServers": {"pw": {"command": "npx"}}}))
    return home


def test_tc_mcp08_client_mode_host_register_stores_mcp(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACKER_NOW", FIXED_NOW)
    home = _home(tmp_path)
    sroot, croot = tmp_path / "server", tmp_path / "client"
    sroot.mkdir()
    croot.mkdir()
    store = Store(sroot)
    commands.init_project(store, "P", force=True, now=NOW)
    port = metatrack_web.serve(store, "127.0.0.1", 0)
    env = _env(home, TRACKER_URL=f"http://127.0.0.1:{port}")
    r = _cli(croot, env, "host", "register")
    assert r.returncode == 0, r.stderr
    rec = store.read_hosts()[0]
    assert [(s["harness"], s["name"]) for s in rec["mcp"]] == [("claude", "codegraph"), ("cursor", "pw")]
    assert rec["remote"] is True
    assert not (croot / ".tracker").exists()
    r = _cli(croot, env, "event", "a", "start", "go", "--harness", "cursor")
    assert r.returncode == 0, r.stderr
    snap = commands.snapshot(store, now=NOW)
    assert snap["agents"][0]["harness"] == "cursor"
    assert snap["agents"][0]["mcp"] == {"configured": ["pw"], "used": {}}


def test_tc_mcp08_post_drops_unknown_keys_and_caps(tmp_path):
    store = Store(tmp_path)
    commands.init_project(store, "P", force=True, now=NOW)
    port = metatrack_web.serve(store, "127.0.0.1", 0)
    good = {"harness": "claude", "scope": "user", "source": "~/.claude.json", "name": "s", "transport": "stdio",
            "command": "c", "urlHost": None, "enabled": True}
    recs = [{**good, "name": f"s{i}", "args": ["x"], "evil": 1} for i in range(1100)] + [{"junk": 1}]
    status, out = _post(port, "/api/host", {"host": {"id": "h", "kind": "metal", "mcp": recs}})
    assert status == 200
    assert len(out["host"]["mcp"]) == 1024
    assert set(out["host"]["mcp"][0]) == set(good)
    status, out = _post(port, "/api/event", {"agent": "a", "state": "start", "pct": 0, "msg": "", "harness": "bogus"})
    assert status == 400 and "bad_harness" in json.dumps(out)
    assert store.read_events("a") == []
    status, _ = _post(port, "/api/event", {"agent": "a", "state": "start", "pct": 0, "msg": "", "harness": "grok"})
    assert status == 200
    assert store.read_events("a")[0]["harness"] == "grok"


def test_tc_mcp09_same_text_on_every_surface(tmp_path):
    home = _home(tmp_path)
    root = tmp_path / "proj"
    root.mkdir()
    store = Store(root)
    commands.init_project(store, "P", force=True, now=NOW)
    host, via = commands.local_host_record(as_id="box", parent=None, label=None, root=root,
                                           environ={"TRACKER_MCP_HOME": str(home), "HOME": str(home)})
    commands.register_host(store, host, remote=False, via=via, now=NOW)
    commands.record_event(store, "a1", "start", 0, "go", now=NOW, host="box", harness="claude")
    store.write_tokens({"agent": "a1", "input": 1, "cacheRead": 0, "output": 1, "mcp": {"browser": 4},
                        "source": "transcript", "t": FIXED_NOW})
    snap = commands.snapshot(store, now=NOW)
    expected = "mcp: browser(4), codegraph"
    assert mcp.usage_line(snap["agents"][0]["mcp"]) == expected

    env = _env(home, TRACKER_HOST="box")
    shown = _cli(root, env, "show").stdout.splitlines()
    assert expected in [ln.strip() for ln in shown]
    tree = _cli(root, env, "hosts", "--tree").stdout.splitlines()
    assert " mcp:2" in tree[0]
    assert "mcp:" in model.tree_lines(model.topology(snap))[0]

    assert expected in [ln.strip() for ln in tui.frame(snap, selected=0, help_open=False).splitlines()]
    assert expected not in tui.frame(snap, selected=1, help_open=False)  # detail follows the selection
    assert gui.layout(snap)["rows"][0]["mcp"] == expected

    window = gui.build_window(store)
    window.withdraw()
    try:
        window.update()
        listbox = next(w for w in window.winfo_children()
                       if w.winfo_class() == "Frame" and w.winfo_children()
                       and w.winfo_children()[0].winfo_class() == "Listbox").winfo_children()[0]
        listbox.selection_set(0)
        window.metatrack_show_detail()  # what <<ListboxSelect>> calls
        assert window.metatrack_detail.get() == expected
    finally:
        window.destroy()
