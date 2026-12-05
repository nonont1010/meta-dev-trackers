"""The Host header must name this tracker (DNS-rebinding guard)."""

from __future__ import annotations

import http.client
import json

import pytest

from metatrack import commands, web
from metatrack.clock import system_now
from metatrack.store import Store


@pytest.fixture()
def port(tmp_path):
    store = Store(tmp_path)
    commands.init_project(store, "demo", force=False, now=system_now())
    return web.serve(store, "127.0.0.1", 0, allow_hosts=("tracker.lan",))


def _req(port: int, method: str, path: str, host: str | None, body: bytes | None = None) -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.putrequest(method, path, skip_host=True)
        if host is not None:
            conn.putheader("Host", host)
        if body is not None:
            conn.putheader("Content-Type", "application/json")
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        resp = conn.getresponse()
        raw = resp.read()
        return resp.status, (json.loads(raw) if raw.startswith(b"{") else {})
    finally:
        conn.close()


@pytest.mark.parametrize("host", ["attacker.example", "attacker.example:4780", "127.0.0.1.attacker.example",
                                  "localhost.evil", "", None, "[::2]:4780"])
@pytest.mark.parametrize("method,path", [("GET", "/api/state"), ("GET", "/"), ("POST", "/api/event")])
def test_foreign_host_refused(port, host, method, path):
    body = b'{"agent":"a","state":"start","pct":1,"msg":"x"}' if method == "POST" else None
    status, obj = _req(port, method, path, host, body)
    assert status == 403
    if obj:
        assert obj["error"]["code"] == "bad_host_header"


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.1:4780", "localhost:4780", "LOCALHOST", "[::1]:4780",
                                  "tracker.lan:4780"])
def test_loopback_and_allowed_hosts_pass(port, host):
    status, obj = _req(port, "GET", "/api/state", host)
    assert status == 200 and "hash" in obj


def test_foreign_host_cannot_write(port, tmp_path):
    body = b'{"agent":"evil","state":"start","pct":1,"msg":"x"}'
    status, _ = _req(port, "POST", "/api/event", "attacker.example", body)
    assert status == 403
    assert not (tmp_path / ".tracker" / "events" / "evil.jsonl").exists()
