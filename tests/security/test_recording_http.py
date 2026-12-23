"""TC-REC08. Recording routes: size caps, same-origin, id and shot validation."""

import http.client
import json
from datetime import datetime, timezone

import pytest

from metatrack import commands, recording, web
from metatrack.store import Store

NOW = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)
WEBM = b"\x1a\x45\xdf\xa3" + b"x" * 20


@pytest.fixture
def server(tmp_path):
    store = Store(tmp_path)
    commands.init_project(store, "P", force=True, now=NOW)
    return store, web.serve(store, "127.0.0.1", 0)


def _req(port, method, path, body=b"", headers=None):
    h = dict(headers or {})
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode()
    if body is not None and "Content-Length" not in h:
        h["Content-Length"] = str(len(body))
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, body=body, headers=h)
        r = conn.getresponse()
        raw = r.read()
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw
    finally:
        conn.close()


def _start(port):
    status, out = _req(port, "POST", "/api/recordings/start", {})
    assert status == 200
    return out["recording"]["id"]


def test_audio_over_cap_is_413_and_body_not_read(server):
    _, port = server
    rid = _start(port)
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.putrequest("POST", f"/api/recordings/{rid}/audio")
        conn.putheader("Content-Type", "audio/webm")
        conn.putheader("Content-Length", str(recording.AUDIO_CHUNK_MAX + 1))
        conn.endheaders()  # no body is ever sent: the server must answer anyway
        r = conn.getresponse()
        assert r.status == 413
        assert json.loads(r.read())["error"]["code"] == "body_too_large"
    finally:
        conn.close()


def test_shot_over_config_cap_is_413(server):
    _, port = server
    assert _req(port, "POST", "/api/recordings/config", {"shotMaxBytes": 16384})[0] == 200
    rid = _start(port)
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.putrequest("POST", f"/api/recordings/{rid}/shot")
        conn.putheader("Content-Type", "image/jpeg")
        conn.putheader("Content-Length", "16385")
        conn.endheaders()
        r = conn.getresponse()
        assert r.status == 413
        assert json.loads(r.read())["error"]["code"] == "body_too_large"
    finally:
        conn.close()


def test_missing_content_length_is_411(server):
    _, port = server
    rid = _start(port)
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.putrequest("POST", f"/api/recordings/{rid}/audio")
        conn.putheader("Content-Type", "audio/webm")
        conn.endheaders()
        r = conn.getresponse()
        assert r.status == 411
        assert json.loads(r.read())["error"]["code"] == "length_required"
    finally:
        conn.close()


@pytest.mark.parametrize("origin", ["http://evil.example", "null"])
@pytest.mark.parametrize("path", ["/api/recordings/config", "/api/recordings/start", "/api/recordings/stop",
                                  "/api/recordings/delete", "/api/recordings/rec-20261205-100000/audio",
                                  "/api/recordings/rec-20261205-100000/shot"])
def test_every_recording_post_refuses_cross_origin(server, origin, path):
    store, port = server
    status, out = _req(port, "POST", path, b"{}", {"Origin": origin, "Content-Type": "audio/webm"})
    assert status == 403 and out["error"]["code"] == "bad_origin"
    assert recording.active(store) is None


@pytest.mark.parametrize("rid", ["..", "%2e%2e", "..%2f..%2fetc", "rec-x", "%2e%2e%2f%2e%2e", "REC-20261205-100000"])
@pytest.mark.parametrize("tail", ["", "/audio", "/states", "/mp4", "/shots/1"])
def test_bad_ids_are_404_on_get(server, rid, tail):
    _, port = server
    assert _req(port, "GET", f"/api/recordings/{rid}{tail}", None)[0] == 404


@pytest.mark.parametrize("rid", ["..", "%2e%2e", "..%2f..%2fetc", "rec-x"])
@pytest.mark.parametrize("kind", ["audio", "shot"])
def test_bad_ids_are_404_on_post(server, rid, kind):
    _, port = server
    mime = "audio/webm" if kind == "audio" else "image/jpeg"
    body = WEBM if kind == "audio" else b"\xff\xd8\xff" + b"x" * 20
    status, out = _req(port, "POST", f"/api/recordings/{rid}/{kind}", body, {"Content-Type": mime})
    assert status == 404


def test_delete_bad_id_is_404(server):
    _, port = server
    assert _req(port, "POST", "/api/recordings/delete", {"id": "../.."})[0] == 404


@pytest.mark.parametrize("n", ["0", "9", "abc", "-1", "1.5", "01x"])
def test_bad_shot_index_is_404(server, n):
    _, port = server
    rid = _start(port)
    assert _req(port, "GET", f"/api/recordings/{rid}/shots/{n}", None)[0] == 404


def test_bad_media_is_400(server):
    _, port = server
    rid = _start(port)
    status, out = _req(port, "POST", f"/api/recordings/{rid}/audio", WEBM, {"Content-Type": "text/plain"})
    assert status == 400 and out["error"]["code"] == "bad_media"
    status, out = _req(port, "POST", f"/api/recordings/{rid}/audio", b"nope" * 8, {"Content-Type": "audio/webm"})
    assert status == 400 and out["error"]["code"] == "bad_media"
    status, out = _req(port, "POST", f"/api/recordings/{rid}/shot", b"nope" * 8, {"Content-Type": "image/jpeg"})
    assert status == 400 and out["error"]["code"] == "bad_media"
