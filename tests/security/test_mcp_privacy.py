"""TC-MCP02. No secret from an MCP config reaches any output or stored file."""

import http.client
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from metatrack import commands, mcp
from metatrack import web as metatrack_web
from metatrack.store import Store

PYTHON = os.environ.get("PYTHON", sys.executable)
NOW = datetime(2026, 12, 2, 15, 0, 0, tzinfo=timezone.utc)
CANARY = "SECRET-CANARY"


def _world(tmp_path):
    home, root = tmp_path / "home", tmp_path / "proj"
    home.mkdir()
    root.mkdir()
    secret = {"args": [CANARY + "-arg"], "env": {"K": CANARY + "-env"}, "environment": {"K": CANARY + "-environment"},
              "headers": {"Authorization": CANARY + "-hdr"}, "cwd": "/" + CANARY + "-cwd", "token": CANARY + "-tok"}

    def put(rel, text):
        p = home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    url = f"https://{CANARY}-user:{CANARY}-pw@api.example.com:8443/{CANARY}-path?key={CANARY}-q#{CANARY}-frag"
    put(".claude.json", json.dumps({"mcpServers": {"a": {"command": "/x/y", **secret},
                                                    "b": {"type": "http", "url": url, **secret}},
                                    "oauthAccount": {"token": CANARY + "-oauth"}}))
    put(".cursor/mcp.json", json.dumps({"mcpServers": {"c": {"url": url, **secret}}}))
    put(".codex/config.toml", f'[mcp_servers.d]\ncommand = "d"\nargs = ["{CANARY}-a"]\n'
        f'[mcp_servers.d.env]\nK = "{CANARY}-e"\n[mcp_servers.e]\nurl = "{url}"\n'
        f'[mcp_servers.e.http_headers]\nAuthorization = "{CANARY}-h"\n')
    put(".config/opencode/opencode.jsonc", json.dumps({"mcp": {"f": {"type": "remote", "url": url,
                                                                       "headers": {"X": CANARY}}}}))
    return home, root, {"TRACKER_MCP_HOME": str(home), "HOME": str(home)}


def _tree_text(path: Path) -> str:
    return "\n".join(p.read_text(errors="replace") for p in path.rglob("*") if p.is_file())


def test_tc_mcp02_no_canary_anywhere(tmp_path):
    home, root, env = _world(tmp_path)
    got = mcp.discover(root, environ=env)
    assert len(got["servers"]) == 6
    assert CANARY not in json.dumps(got)
    assert {s["urlHost"] for s in got["servers"] if s["urlHost"]} == {"api.example.com"}
    assert all(not str(home) in json.dumps(s) for s in got["servers"])

    # host record: a hand-built record that carries secrets in extra keys is also scrubbed
    store = Store(root)
    commands.init_project(store, "P", force=True, now=NOW)
    dirty = [{**s, "args": [CANARY], "env": {"K": CANARY}, "headers": {"A": CANARY}, "url": CANARY} for s in got["servers"]]
    commands.register_host(store, {"id": "box", "kind": "metal", "mcp": dirty}, remote=False, via="local", now=NOW)
    commands.register_local_host(store, as_id="box2", parent=None, label=None, now=NOW, environ=env, root=root)
    commands.record_event(store, "a1", "start", 0, "", now=NOW, host="box", harness="claude")
    snap = commands.snapshot(store, now=NOW)
    assert CANARY not in json.dumps(snap)
    assert CANARY not in _tree_text(root / ".tracker")

    cli_env = {**os.environ, **env, "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")])}
    r = subprocess.run([PYTHON, "-m", "metatrack", "--root", str(root), "--json", "mcp"], env=cli_env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert CANARY not in r.stdout + r.stderr
    assert len(json.loads(r.stdout)["servers"]) == 6
    r = subprocess.run([PYTHON, "-m", "metatrack", "--root", str(root), "mcp"], env=cli_env,
                       capture_output=True, text=True, timeout=60)
    assert CANARY not in r.stdout + r.stderr

    for k, v in env.items():
        os.environ[k] = v
    try:
        port = metatrack_web.serve(store, "127.0.0.1", 0)
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/api/mcp")
        resp = conn.getresponse()
        body = resp.read().decode()
        assert resp.status == 200 and CANARY not in body
        assert len(json.loads(body)["servers"]) == 6
        conn.request("GET", "/api/state")
        assert CANARY not in conn.getresponse().read().decode()
        conn.close()
    finally:
        for k in env:
            os.environ.pop(k, None)


def test_mcp_never_spawns_a_process(tmp_path, monkeypatch):
    home, root, env = _world(tmp_path)

    def boom(*a, **k):
        raise AssertionError("process spawned")

    monkeypatch.setattr(subprocess, "Popen", boom)
    monkeypatch.setattr(os, "system", boom)
    assert len(mcp.discover(root, environ=env)["servers"]) == 6
    src = (Path(mcp.__file__)).read_text()
    assert "subprocess" not in src and "socket" not in src
