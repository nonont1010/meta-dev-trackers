"""TC-REC09 over HTTP, plus start/stop/config, shots, states and recorder_loop."""

import http.client
import json
import threading
from datetime import datetime, timezone

import pytest

from metatrack import commands, recording, web
from metatrack.store import Store

NOW = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)
JPEG = b"\xff\xd8\xff\xe0" + b"j" * 40


@pytest.fixture
def server(tmp_path):
    store = Store(tmp_path)
    commands.init_project(store, "P", force=True, now=NOW)
    return store, web.serve(store, "127.0.0.1", 0)


def _req(port, method, path, body=None, headers=None):
    h = dict(headers or {})
    if isinstance(body, dict):
        body = json.dumps(body).encode()
    if body is not None:
        h["Content-Length"] = str(len(body))
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, body=body, headers=h)
        r = conn.getresponse()
        return r, r.read()
    finally:
        conn.close()


def _json(port, method, path, body=None):
    r, raw = _req(port, method, path, body)
    return r.status, json.loads(raw)


def test_tc_rec09_audio_roundtrip(server):
    _, port = server
    rid = _json(port, "POST", "/api/recordings/start", {"label": "t"})[1]["recording"]["id"]
    chunks = [b"\x1a\x45\xdf\xa3" + b"a" * 100, b"b" * 77, b"c" * 5000]
    for c in chunks:
        r, raw = _req(port, "POST", f"/api/recordings/{rid}/audio", c, {"Content-Type": "audio/webm;codecs=opus"})
        assert r.status == 200 and json.loads(raw)["ok"] is True
    r, raw = _req(port, "GET", f"/api/recordings/{rid}/audio")
    assert r.status == 200
    assert r.getheader("Content-Type") == "audio/webm"
    assert int(r.getheader("Content-Length")) == sum(map(len, chunks))
    assert raw == b"".join(chunks)
    assert _json(port, "GET", f"/api/recordings/{rid}")[1]["recording"]["audioChunks"] == 3


def test_start_stop_config_list_delete(server):
    _, port = server
    status, out = _json(port, "POST", "/api/recordings/config", {"chunkSec": 5})
    assert status == 200 and out["config"]["chunkSec"] == 5
    assert _json(port, "GET", "/api/recordings/config")[1]["config"]["chunkSec"] == 5
    assert _json(port, "POST", "/api/recordings/config", {"nope": 1})[0] == 400
    assert _json(port, "POST", "/api/recordings/config", {"reset": True})[1]["config"]["chunkSec"] == 10
    rid = _json(port, "POST", "/api/recordings/start", {})[1]["recording"]["id"]
    assert _json(port, "POST", "/api/recordings/start", {})[0] == 409
    assert _json(port, "GET", "/api/recordings")[1]["active"] is not None
    assert _json(port, "POST", "/api/recordings/delete", {"id": rid})[0] == 409
    status, out = _json(port, "POST", "/api/recordings/stop", {})
    assert status == 200 and out["recording"]["stopReason"] == "user"
    assert _json(port, "POST", "/api/recordings/stop", {})[0] == 409
    assert _json(port, "POST", "/api/recordings/delete", {"id": rid})[0] == 200
    assert _json(port, "GET", f"/api/recordings/{rid}")[0] == 404


def test_shot_upload_and_fetch(server):
    _, port = server
    rid = _json(port, "POST", "/api/recordings/start", {})[1]["recording"]["id"]
    r, raw = _req(port, "POST", f"/api/recordings/{rid}/shot", JPEG, {"Content-Type": "image/jpeg"})
    assert r.status == 200
    r, raw = _req(port, "GET", f"/api/recordings/{rid}/shots/1")
    assert r.status == 200 and r.getheader("Content-Type") == "image/jpeg"
    assert raw[:3] == b"\xff\xd8\xff" and raw == JPEG


def test_states_after_tick(server):
    store, port = server
    rid = _json(port, "POST", "/api/recordings/start", {})[1]["recording"]["id"]
    commands.record_tick(store, now=datetime.now(timezone.utc))
    states = _json(port, "GET", f"/api/recordings/{rid}/states")[1]["states"]
    assert len(states) == 1 and "snapshot" in states[0]


def test_recorder_loop_ticks_and_stops(tmp_path, monkeypatch):
    store = Store(tmp_path)
    commands.init_project(store, "P", force=True, now=NOW)
    commands.record_start(store, now=datetime.now(timezone.utc))
    monkeypatch.setattr(web, "RECORD_IDLE_SEC", 0.01)
    monkeypatch.setattr(web, "RECORD_TICK_SEC", 0.01)
    stop = threading.Event()
    t = threading.Thread(target=web.recorder_loop, args=(store, stop), daemon=True)
    t.start()
    for _ in range(200):
        if recording.active(store)["states"] >= 1:
            break
        stop.wait(0.01)
    assert recording.active(store)["states"] >= 1
    stop.set()
    t.join(2)
    assert not t.is_alive()


def test_start_recorder_returns_event(tmp_path):
    store = Store(tmp_path)
    commands.init_project(store, "P", force=True, now=NOW)
    ev = web.start_recorder(store)
    assert isinstance(ev, threading.Event)
    ev.set()
