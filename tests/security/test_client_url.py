"""TC-REM02. Client URL policy: loopback only, no proxy, no redirects, nothing sent first."""

import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from metatrack import client as client_mod
from metatrack.client import Client, check_url
from metatrack.errors import TrackerError

BAD = [
    "http://10.0.0.8:4780",
    "http://192.168.1.2",
    "http://example.com",
    "ftp://127.0.0.1",
    "http://user:pw@127.0.0.1:1",
    "http://127.0.0.1:1/path",
]


@pytest.fixture
def no_network(monkeypatch):
    calls = []

    def boom(self, *a, **k):
        calls.append(a)
        raise AssertionError("a request was sent")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", boom)
    return calls


@pytest.mark.parametrize("url", BAD)
def test_bad_urls_rejected_and_nothing_sent(url, no_network):
    with pytest.raises(TrackerError) as ei:
        Client(url, host_id="h")
    assert ei.value.code == "bad_url"
    with pytest.raises(TrackerError):
        check_url(url)
    assert no_network == []


def test_allow_insecure_accepts_lan_and_warns_every_call():
    warnings = []

    class Resp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return b'{"ok":true,"x":1}'

    class FakeOpener:
        def __init__(self):
            self.n = 0

        def open(self, req, timeout=None):
            self.n += 1
            return Resp()

    op = FakeOpener()
    cl = Client("http://192.168.1.2:4780", host_id="h", allow_insecure=True, warn=warnings.append, opener=op)
    assert cl.insecure
    assert cl.get("/api/state") == {"x": 1}
    cl.post("/api/event", {})
    assert op.n == 2 and len(warnings) == 2
    assert "192.168.1.2" in warnings[0]
    # a path is still refused even when insecure is allowed
    with pytest.raises(TrackerError) as ei:
        check_url("http://192.168.1.2/p", allow_insecure=True)
    assert ei.value.code == "bad_url"


def test_loopback_forms_accepted():
    for u in ("http://127.0.0.1:4780", "http://localhost:1", "http://[::1]:5", "http://127.0.0.1:9/"):
        base, insecure = check_url(u)
        assert not insecure and not base.endswith("/")


class _Server:
    def __init__(self, handler):
        self.srv = HTTPServer(("127.0.0.1", 0), handler)
        self.port = self.srv.server_address[1]
        self.t = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.t.start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def test_http_proxy_env_is_ignored(monkeypatch):
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(dict(self.headers))
            body = b'{"ok":true,"hello":"world"}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    s = _Server(H)
    try:
        for k in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
            monkeypatch.setenv(k, "http://127.0.0.1:9")
        monkeypatch.delenv("NO_PROXY", raising=False)
        monkeypatch.delenv("no_proxy", raising=False)
        cl = Client(f"http://127.0.0.1:{s.port}", host_id="px-host")
        assert cl.get("/api/state") == {"hello": "world"}
    finally:
        s.close()
    assert len(seen) == 1
    assert seen[0].get("X-Tracker-Remote") == "1" and seen[0].get("X-Tracker-Host") == "px-host"


def test_redirect_is_refused_not_followed():
    hits = []

    class Target(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *a):
            pass

    t = _Server(Target)

    class Redir(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{t.port}/stolen")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(n)
            self.do_GET()

        def log_message(self, *a):
            pass

    r = _Server(Redir)
    try:
        cl = Client(f"http://127.0.0.1:{r.port}", host_id="h")
        with pytest.raises(TrackerError) as ei:
            cl.get("/api/state")
        assert ei.value.code == "bad_url"
        with pytest.raises(TrackerError) as ei:
            cl.post("/api/event", {"agent": "a"})
        assert ei.value.code == "bad_url"
    finally:
        r.close()
        t.close()
    assert hits == []


def test_cli_with_lan_tracker_url_exits_1_fast(tmp_path):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")]),
           "TRACKER_URL": "http://10.0.0.8:4780", "TRACKER_HOST": "h"}
    t0 = time.monotonic()
    p = subprocess.run([sys.executable, "-m", "metatrack", "--root", str(tmp_path), "--json",
                        "event", "api", "start", "1", "x"],
                       env=env, capture_output=True, text=True, timeout=30, cwd=os.getcwd())
    assert time.monotonic() - t0 < 3
    assert p.returncode == 1
    assert "bad_url" in (p.stdout + p.stderr)
    assert list(tmp_path.iterdir()) == []
