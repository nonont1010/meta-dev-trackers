"""TC-REM01 (client mode end to end), TC-REM03 (header labels), TC-REM04 (remote scrape)."""

import http.client
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from metatrack import cli, commands, transcripts
from metatrack import web as metatrack_web
from metatrack.client import Client
from metatrack.errors import ValidationError
from metatrack.store import Store

FIXED_NOW = "2026-12-02T15:00:00.000Z"
NOW = datetime(2026, 12, 2, 15, 0, 0, tzinfo=timezone.utc)
FIX = Path(__file__).resolve().parents[1] / "fixtures" / "transcripts"
PYTHON = os.environ.get("PYTHON", sys.executable)


@pytest.fixture(autouse=True)
def _now(monkeypatch):
    monkeypatch.setenv("TRACKER_NOW", FIXED_NOW)


def _server(tmp_path, agents=None):
    root = tmp_path / "server"
    root.mkdir()
    store = Store(root)
    commands.init_project(store, "P", force=True, now=NOW)
    if agents is not None:
        plan = store.load_plan()
        plan["agents"] = agents
        store.save_plan(plan)
    return store, metatrack_web.serve(store, "127.0.0.1", 0)


def _req(port, method, path, payload=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        h = dict(headers or {})
        body = None
        if payload is not None:
            body = json.dumps(payload).encode()
            h["Content-Type"] = "application/json"
            h["Content-Length"] = str(len(body))
        conn.request(method, path, body=body, headers=h)
        r = conn.getresponse()
        return r.status, json.loads(r.read())
    finally:
        conn.close()


def _cli(cwd, port, args, extra_env=None, root=None):
    base = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "TRACKER_HARNESS")}
    env = {**base, "PYTHONPATH": os.pathsep.join([str(Path("src").resolve()), os.environ.get("PYTHONPATH", "")]),
           "TRACKER_NOW": FIXED_NOW, "TRACKER_HOST": "rem-host", "TRACKER_URL": f"http://127.0.0.1:{port}",
           **(extra_env or {})}
    cmd = [PYTHON, "-m", "metatrack"]
    if root is not None:
        cmd += ["--root", str(root)]
    return subprocess.run(cmd + ["--json", *args], env=env, capture_output=True, text=True, cwd=cwd, timeout=60)


def test_tc_rem01_client_mode_posts_and_writes_nothing_locally(tmp_path):
    store, port = _server(tmp_path)
    client_dir = tmp_path / "client"
    client_dir.mkdir()

    p = _cli(client_dir, port, ["event", "api", "start", "10", "hello"])
    assert p.returncode == 0, p.stderr
    lines = [json.loads(x) for x in (store.root / ".tracker" / "events" / "api.jsonl").read_text().splitlines()]
    assert lines and lines[-1]["host"] == "rem-host"

    for args in (["show"], ["hosts", "--tree"], ["host", "register"]):
        p = _cli(client_dir, port, args)
        assert p.returncode == 0, (args, p.stderr, p.stdout)
    # same with an explicit (empty) --root
    p = _cli(client_dir, port, ["event", "api", "progress", "20", "again"], root=client_dir)
    assert p.returncode == 0, p.stderr
    assert list(client_dir.iterdir()) == []
    assert any(h["id"] for h in store.read_hosts())

    p = _cli(client_dir, port, ["init"])
    assert p.returncode == 1
    assert "not_remote" in p.stdout + p.stderr
    assert list(client_dir.iterdir()) == []


def _host(hid="hh"):
    return {"id": hid, "kind": "metal", "arch": "x86_64", "os": "linux"}


def test_tc_rem03_remote_header_sets_remote_and_via(tmp_path):
    store, port = _server(tmp_path)
    st, _ = _req(port, "POST", "/api/host", {"host": {**_host("a"), "remote": False, "via": "local"}},
                 {"X-Tracker-Remote": "1"})
    assert st == 200
    a = next(h for h in store.read_hosts() if h["id"] == "a")
    assert a["remote"] is True and a["via"] == "ssh-tunnel"

    st, _ = _req(port, "POST", "/api/host", {"host": {**_host("b"), "remote": True, "via": "ssh-tunnel"}})
    assert st == 200
    b = next(h for h in store.read_hosts() if h["id"] == "b")
    assert b["remote"] is False and b["via"] == "local"


def test_tc_rem03_host_header_fills_event_host_body_wins(tmp_path):
    store, port = _server(tmp_path)
    st, _ = _req(port, "POST", "/api/event", {"agent": "api", "state": "start", "pct": 1, "msg": "m"},
                 {"X-Tracker-Host": "hdr-host"})
    assert st == 200
    st, _ = _req(port, "POST", "/api/event", {"agent": "api", "state": "progress", "pct": 2, "msg": "m",
                                              "host": "body-host"}, {"X-Tracker-Host": "hdr-host"})
    assert st == 200
    ev = [json.loads(x) for x in (store.root / ".tracker" / "events" / "api.jsonl").read_text().splitlines()]
    assert [e["host"] for e in ev] == ["hdr-host", "body-host"]


# -- TC-REM04 ---------------------------------------------------------------


class _Capture:
    """Wraps a real opener and records request bodies."""

    def __init__(self, inner):
        self.inner = inner
        self.bodies = []

    def open(self, req, timeout=None):
        if req.data:
            self.bodies.append(req.data)
        return self.inner.open(req, timeout=timeout)


def _scrape_setup(tmp_path, monkeypatch):
    store, port = _server(tmp_path, agents=[{"id": "c", "harness": "claude", "session": "s1"}])
    claude = tmp_path / "claude"
    proj = claude / "projects" / "-work"
    proj.mkdir(parents=True)
    shutil.copy(FIX / "claude" / "basic.jsonl", proj / "s1.jsonl")
    monkeypatch.setenv("TRACKER_CLAUDE_HOMES", str(claude))
    client_root = tmp_path / "clientroot"
    client_root.mkdir()
    cl = Client(f"http://127.0.0.1:{port}", host_id="rem-host")
    cap = _Capture(cl._opener)
    cl._opener = cap
    return store, cl, cap, client_root


def _tok(store, aid):
    return json.loads((store.root / ".tracker" / "tokens" / f"{aid}.json").read_text())


def test_tc_rem04_remote_scrape_posts_counts_only(tmp_path, monkeypatch):
    store, cl, cap, client_root = _scrape_setup(tmp_path, monkeypatch)
    assert cli._dispatch_remote(cl, client_root, True, ["scrape"]) == 0
    tok = _tok(store, "c")
    assert tok["source"] == "transcript" and tok["output"] == 100
    assert cap.bodies
    for body in cap.bodies:
        assert b"SECRET-CANARY" not in body and b"done" not in body
    assert list(client_root.iterdir()) == []


def test_tc_rem04_manual_sample_kept_unless_force(tmp_path, monkeypatch):
    store, cl, cap, client_root = _scrape_setup(tmp_path, monkeypatch)
    commands.record_tokens(store, "c", 1, 2, 3, None, "m", now=NOW)
    assert _tok(store, "c")["source"] == "manual"
    assert cli._dispatch_remote(cl, client_root, True, ["scrape"]) == 0
    assert _tok(store, "c")["input"] == 1 and _tok(store, "c")["source"] == "manual"
    assert cli._dispatch_remote(cl, client_root, True, ["scrape", "--force"]) == 0
    assert _tok(store, "c")["source"] == "transcript" and _tok(store, "c")["output"] == 100
    for body in cap.bodies:
        assert b"SECRET-CANARY" not in body


def test_tc_rem04_links_endpoint_has_ids_only(tmp_path, monkeypatch):
    store, cl, cap, _ = _scrape_setup(tmp_path, monkeypatch)
    links = cl.get("/api/scrape/links")["agents"]
    assert links[0]["id"] == "c" and links[0]["source"] is None
    assert transcripts.scrape_links(store)["agents"][0]["session"] == "s1"


@pytest.mark.parametrize("bad", [
    {"agent": "c", "input": -1},
    {"agent": "c", "output": True},
    {"agent": "c", "input": 1.5},
    {"agent": "c", "model": "x" * 129},
])
def test_tc_rem04_accept_samples_rejects_bad_sample(tmp_path, bad):
    store, _ = _server(tmp_path, agents=[{"id": "c"}])
    with pytest.raises(ValidationError) as ei:
        transcripts.accept_samples(store, [bad], now=NOW)
    assert ei.value.code == "bad_sample"
    with pytest.raises(ValidationError) as ei:
        transcripts.accept_samples(store, "nope", now=NOW)
    assert ei.value.code == "bad_sample"
