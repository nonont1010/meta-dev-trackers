"""TC-FB06. Preview origins are loopback only."""

import http.client
import json

from metatrack import web
from metatrack.store import Store


def _post(port, origin, payload):
    body = json.dumps(payload).encode("utf-8")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(
            "POST",
            "/api/feedback",
            body=body,
            headers={
                "Content-Type": "application/json",
                "Content-Length": str(len(body)),
                "Origin": origin,
            },
        )
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read()), resp.getheader("Access-Control-Allow-Origin")
    finally:
        conn.close()


def test_tc_fb06_loopback_origin_allowed_lan_origin_rejected(tmp_path):
    store = Store(tmp_path)
    store.save_plan(
        {
            "project": "Demo",
            "previewOrigins": [
                "http://127.0.0.1:5173",
                "http://10.0.0.8:5173",
                "*",
            ],
        }
    )
    port = web.serve(store, "127.0.0.1", 0)
    status, body, allow = _post(port, "http://127.0.0.1:5173", {"text": "from the preview"})
    assert status == 200
    assert body["ok"] is True
    assert allow == "http://127.0.0.1:5173"

    status, body, allow = _post(port, "http://10.0.0.8:5173", {"text": "from the lan"})
    assert status == 403
    assert body["error"]["code"] == "bad_origin"
    assert allow is None
