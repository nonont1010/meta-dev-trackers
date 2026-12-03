import time
from datetime import datetime, timezone

from metatrack import commands
from metatrack.store import Store

NOW = datetime(2026, 12, 2, 0, 0, 0, tzinfo=timezone.utc)


# --- TC-O01: snapshot of 100 agents x 20 events under 1.0s, one sample ----


def test_snapshot_100_agents_20_events_under_one_second(tmp_path):
    store = Store(tmp_path)
    commands.init_project(store, "Perf", force=False, now=NOW)
    plan = store.load_plan()
    for i in range(100):
        aid = f"agent{i}"
        plan["agents"].append(
            {
                "id": aid, "name": aid, "role": "backend", "model": "sonnet",
                "phase": "p1", "wave": 1, "kind": "agent", "owns": [], "desc": "",
            }
        )
    store.save_plan(plan)

    for i in range(100):
        aid = f"agent{i}"
        for j in range(20):
            store.append_event(
                {
                    "t": f"2026-12-02T00:00:{j:02d}.000Z",
                    "agent": aid,
                    "state": "progress",
                    "pct": j * 5,
                    "msg": f"step {j}",
                }
            )

    start = time.monotonic()
    snap = commands.snapshot(store, now=NOW)
    elapsed = time.monotonic() - start

    assert len(snap["agents"]) == 100
    assert elapsed < 1.0
