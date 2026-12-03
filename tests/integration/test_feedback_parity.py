"""TC-P04. CLI feedback add and POST /api/feedback share a snapshot hash."""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
from pathlib import Path

from metatrack import web
from metatrack.store import Store

FIXED_NOW = "2026-12-02T15:00:00.000Z"
PYTHON = os.environ.get("PYTHON", sys.executable)


def test_tc_p04_cli_and_http_feedback_hash(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACKER_NOW", FIXED_NOW)
    cli_root = tmp_path / "cli"
    http_root = tmp_path / "http"
    cli_root.mkdir()
    http_root.mkdir()

    env = {**os.environ, "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")]), "TRACKER_NOW": FIXED_NOW}
    result = subprocess.run(
        [PYTHON, "-m", "metatrack", "--root", str(cli_root), "--json", "feedback", "add", "routes landed"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    cli_hash = json.loads(result.stdout)["snapshotHash"]

    port = web.serve(Store(http_root), "127.0.0.1", 0)
    body = json.dumps({"text": "routes landed"}).encode("utf-8")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(
            "POST",
            "/api/feedback",
            body=body,
            headers={"Content-Type": "application/json", "Content-Length": str(len(body))},
        )
        resp = conn.getresponse()
        payload = json.loads(resp.read())
    finally:
        conn.close()
    assert resp.status == 200
    assert payload["snapshotHash"] == cli_hash
