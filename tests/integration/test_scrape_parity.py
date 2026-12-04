"""TC-P05. CLI scrape and POST /api/scrape give the same snapshot hash."""

from __future__ import annotations

import http.client
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from metatrack import commands, web
from metatrack.store import Store

FIXED_NOW = "2026-12-02T15:00:00.000Z"
PYTHON = os.environ.get("PYTHON", sys.executable)
FIX = Path(__file__).resolve().parents[1] / "fixtures" / "transcripts"
NOW = datetime(2026, 12, 2, 15, tzinfo=timezone.utc)


def _root(path: Path) -> None:
    path.mkdir()
    store = Store(path)
    commands.init_project(store, "P", force=True, now=NOW)
    plan = store.load_plan()
    plan["agents"] = [{"id": "c", "harness": "claude", "session": "s1", "model": "sonnet"}]
    store.save_plan(plan)


def test_tc_p05_cli_and_http_scrape_hash(tmp_path, monkeypatch):
    claude = tmp_path / "claude"
    (claude / "projects" / "-w").mkdir(parents=True)
    shutil.copy(FIX / "claude" / "basic.jsonl", claude / "projects" / "-w" / "s1.jsonl")
    env_extra = {"TRACKER_NOW": FIXED_NOW, "TRACKER_CLAUDE_HOMES": str(claude),
                 "TRACKER_AGY_HOME": str(tmp_path / "agy")}
    for k, v in env_extra.items():
        monkeypatch.setenv(k, v)
    cli_root, http_root = tmp_path / "cli", tmp_path / "http"
    _root(cli_root)
    _root(http_root)

    env = {**os.environ, "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")]), **env_extra}
    result = subprocess.run(
        [PYTHON, "-m", "metatrack", "--root", str(cli_root), "--json", "scrape"],
        env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["written"] == ["c"]

    port = web.serve(Store(http_root), "127.0.0.1", 0)
    body = b"{}"
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("POST", "/api/scrape", body=body,
                     headers={"Content-Type": "application/json", "Content-Length": str(len(body))})
        resp = conn.getresponse()
        payload = json.loads(resp.read())
    finally:
        conn.close()
    assert resp.status == 200, payload
    assert payload["written"] == ["c"]
    assert payload["snapshotHash"] == out["snapshotHash"]
