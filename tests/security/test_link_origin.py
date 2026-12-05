"""TC-TX18. Every write route except feedback is same-origin only; previewOrigins does not open them."""

import http.client
import json
from datetime import datetime, timezone

import pytest

from metatrack import commands, web
from metatrack.store import Store

NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)
PREVIEW = "http://127.0.0.1:5173"


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACKER_AGY_HOME", str(tmp_path / "agy"))
    monkeypatch.setenv("TRACKER_CLAUDE_HOMES", str(tmp_path / "claude"))
    store = Store(tmp_path)
    commands.init_project(store, "P", force=True, now=NOW)
    plan = store.load_plan()
    plan["agents"] = [{"id": "api"}]
    plan["previewOrigins"] = [PREVIEW]
    store.save_plan(plan)
    return store, web.serve(store, "127.0.0.1", 0)


def _post(port, path, body, origin=None):
    data = json.dumps(body).encode()
    headers = {"Content-Type": "text/plain", "Content-Length": str(len(data))}
    if origin:
        headers["Origin"] = origin
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("POST", path, body=data, headers=headers)
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read())
    finally:
        conn.close()


@pytest.mark.parametrize("origin", [PREVIEW, "http://evil.example", "null"])
@pytest.mark.parametrize("path,body", [("/api/link", {"id": "api", "harness": "claude", "session": "s1"}),
                                       ("/api/scrape", {})])
def test_tc_tx18_cross_origin_is_refused(server, origin, path, body):
    store, port = server
    status, payload = _post(port, path, body, origin)
    assert status == 403 and payload["error"]["code"] == "bad_origin"
    assert store.load_plan()["agents"] == [{"id": "api"}]


WRITE_ROUTES = ["/api/init", "/api/event", "/api/set", "/api/check", "/api/phase", "/api/tokens",
                "/api/import-tasks", "/api/plan", "/api/app", "/api/sound-presets"]


@pytest.mark.parametrize("origin", [PREVIEW, "http://evil.example"])
@pytest.mark.parametrize("path", WRITE_ROUTES)
def test_every_write_route_refuses_cross_origin(server, origin, path):
    store, port = server
    before = sorted(p.name for p in (store.root / ".tracker").rglob("*"))
    plan = store.load_plan()
    status, payload = _post(port, path, {"id": "api", "event": "start", "name": "X"}, origin)
    assert status == 403 and payload["error"]["code"] == "bad_origin"
    assert sorted(p.name for p in (store.root / ".tracker").rglob("*")) == before
    assert store.load_plan() == plan


def test_feedback_still_accepts_preview_origin(server):
    _, port = server
    status, payload = _post(port, "/api/feedback", {"id": "x"}, PREVIEW)
    assert not (status == 403 and payload.get("error", {}).get("code") == "bad_origin")


def test_same_origin_and_no_origin_work(server):
    store, port = server
    status, _ = _post(port, "/api/link", {"id": "api", "harness": "claude", "session": "s1"},
                      f"http://127.0.0.1:{port}")
    assert status == 200
    status, payload = _post(port, "/api/scrape", {})
    assert status == 200 and payload["skipped"] == [{"id": "api", "reason": "not_found"}]


def test_sessions_get(server):
    _, port = server
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", "/api/sessions?here=1")
        resp = conn.getresponse()
        payload = json.loads(resp.read())
    finally:
        conn.close()
    assert resp.status == 200 and payload == {"sessions": [], "errors": []}
