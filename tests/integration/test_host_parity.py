"""TC-P06. A host registered locally and the same host posted remotely give equal snapshots,
apart from the remote/via/t labels."""

import http.client
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from metatrack import commands, model
from metatrack import web as metatrack_web
from metatrack.hosts import DictProbe
from metatrack.store import Store

FIXED_NOW = "2026-12-02T15:00:00.000Z"
NOW = datetime(2026, 12, 2, 15, 0, 0, tzinfo=timezone.utc)
PROBES = Path(__file__).resolve().parents[1] / "fixtures" / "probes"


def _norm(snap):
    snap = json.loads(json.dumps(snap))
    for h in snap["hosts"]:
        for k in ("remote", "via", "t"):
            h.pop(k, None)
    snap["hash"] = ""
    snap["hash"] = model.canonical_hash(snap)
    return snap


@pytest.mark.parametrize("case", ["ubuntu-metal-x86_64", "docker-arm64", "graviton-kvm-vm"])
def test_tc_p06_local_and_remote_registration_match(tmp_path, monkeypatch, case):
    monkeypatch.setenv("TRACKER_NOW", FIXED_NOW)
    probe = DictProbe(json.loads((PROBES / f"{case}.json").read_text()))

    a_root = tmp_path / "a"
    a_root.mkdir()
    store_a = Store(a_root)
    commands.init_project(store_a, "P", force=True, now=NOW)
    commands.register_local_host(store_a, as_id="par-host", parent=None, label="lbl", now=NOW, probe=probe)

    b_root = tmp_path / "b"
    b_root.mkdir()
    store_b = Store(b_root)
    commands.init_project(store_b, "P", force=True, now=NOW)
    port = metatrack_web.serve(store_b, "127.0.0.1", 0)
    host, _via = commands.local_host_record(as_id="par-host", parent=None, label="lbl", probe=probe)
    body = json.dumps({"host": host}).encode()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("POST", "/api/host", body=body,
                 headers={"Content-Type": "application/json", "Content-Length": str(len(body)),
                          "X-Tracker-Remote": "1"})
    r = conn.getresponse()
    assert r.status == 200, r.read()
    conn.close()

    rb = next(h for h in store_b.read_hosts() if h["id"] == "par-host")
    assert rb["remote"] is True and rb["via"] == "ssh-tunnel"

    sa = commands.snapshot(store_a, now=NOW)
    sb = commands.snapshot(store_b, now=NOW)
    # roots differ and are excluded from the hash; compare everything else
    na, nb = _norm(sa), _norm(sb)
    assert na["hosts"] and na["hosts"] == nb["hosts"]
    assert na["hash"] == nb["hash"]
