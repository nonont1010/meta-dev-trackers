"""System tests for the metatrack.web HTTP adapter.

Each test starts a real threading server on 127.0.0.1:0 and talks to it
over a socket, since web.py is a thin adapter over metatrack.commands.
"""

from __future__ import annotations

import http.client
import json

from metatrack import web
from metatrack.store import Store


def _start(tmp_path):
    store = Store(tmp_path)
    port = web.serve(store, "127.0.0.1", 0)
    return store, port


def _get(port, path):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def _post(port, path, payload_bytes):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(
            "POST",
            path,
            body=payload_bytes,
            headers={"Content-Type": "application/json", "Content-Length": str(len(payload_bytes))},
        )
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


# --- TC-H13: healthz ok; HTML has id="project" and safeHref; -------------
# --- /api/state project matches the init name -----------------------------


def test_healthz_index_html_and_state_round_trip(tmp_path):
    store, port = _start(tmp_path)

    status, body = _get(port, "/healthz")
    assert status == 200
    assert body == b"ok"

    status, body = _get(port, "/")
    assert status == 200
    html = body.decode("utf-8")
    assert 'id="project"' in html
    assert "function safeHref(url) {" in html

    status, body = _post(port, "/api/init", json.dumps({"name": "Demo Project"}).encode("utf-8"))
    assert status == 200
    result = json.loads(body)
    assert result["ok"] is True
    assert result["project"] == "Demo Project"

    status, body = _get(port, "/api/state")
    assert status == 200
    state = json.loads(body)
    assert state["project"] == "Demo Project"
    assert "ok" not in state  # /api/state is the snapshot itself, no wrapper


# --- TC-N09: bad id is 400; an oversized body is 400 with no side effect --


def test_post_event_empty_agent_is_400_bad_id(tmp_path):
    store, port = _start(tmp_path)
    status, body = _post(port, "/api/event", json.dumps({"agent": "", "state": "start"}).encode("utf-8"))
    assert status == 400
    err = json.loads(body)
    assert err["ok"] is False
    assert err["error"]["code"] == "bad_id"


def test_post_oversized_body_is_400_and_writes_no_event_file(tmp_path):
    store, port = _start(tmp_path)
    payload = json.dumps({"agent": "api", "state": "start", "msg": "x" * 70000}).encode("utf-8")
    assert len(payload) > 65536

    status, body = _post(port, "/api/event", payload)
    assert status == 400
    err = json.loads(body)
    assert err["ok"] is False
    assert err["error"]["code"] == "body_too_large"

    assert store.read_events("api") == []


# --- a few more sanity checks on routing, kept intentionally small --------


def test_get_agent_events_round_trips(tmp_path):
    store, port = _start(tmp_path)
    _post(port, "/api/init", json.dumps({"name": "Demo"}).encode("utf-8"))
    _post(port, "/api/event", json.dumps({"agent": "coder", "state": "start", "msg": "go"}).encode("utf-8"))

    status, body = _get(port, "/api/agent/coder")
    assert status == 200
    result = json.loads(body)
    assert result["id"] == "coder"
    assert len(result["events"]) == 1
    assert result["events"][0]["msg"] == "go"


def test_unknown_route_is_404(tmp_path):
    store, port = _start(tmp_path)
    status, body = _get(port, "/does/not/exist")
    assert status == 404
    err = json.loads(body)
    assert err["ok"] is False
