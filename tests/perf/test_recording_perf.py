"""TC-REC11: a simulated 24 h run at 60 s state intervals."""

import time
from datetime import datetime, timedelta, timezone

from metatrack import recording as rec
from metatrack.store import Store

T0 = datetime(2026, 12, 5, 0, 0, 0, tzinfo=timezone.utc)


def test_tc_rec11_24h_of_state_frames(tmp_path):
    store = Store(tmp_path)
    rid = rec.start(store, now=T0)["recording"]["id"]
    snap = {"hash": "h", "root": "/r", "agents": [{"id": "a", "pct": 1}] * 3}
    t0 = time.perf_counter()
    for s in range(0, 86400, 60):
        m = rec.tick(store, now=T0 + timedelta(seconds=s), snapshot_fn=lambda: snap)
        assert m["stoppedAt"] is None
    m = rec.get(store, rid)
    assert m["states"] == 1440
    m = rec.tick(store, now=T0 + timedelta(seconds=86400), snapshot_fn=lambda: snap)
    elapsed = time.perf_counter() - t0
    assert m["stopReason"] == "max_duration"
    assert m["states"] == 1440
    assert len(rec.read_states(store, rid, limit=0)) == 1440
    assert m["bytes"] == m["stateBytes"] < rec.DEFAULTS["maxBytes"]
    assert elapsed < 5, elapsed
