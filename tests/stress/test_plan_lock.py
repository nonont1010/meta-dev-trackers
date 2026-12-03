import json
import threading
import time
from datetime import datetime, timezone

from metatrack import commands
from metatrack.store import Store

NOW = datetime(2026, 12, 2, 0, 0, 0, tzinfo=timezone.utc)


# --- TC-I03: 8 threads set_phase on two phases ---------------------------


def test_concurrent_set_phase(tmp_path):
    store = Store(tmp_path, lock_wait=10.0, lock_stale=30.0)
    commands.init_project(store, "Demo", force=False, now=NOW)
    plan = store.load_plan()
    plan["phases"] = [
        {"id": "p1", "name": "P1", "status": "pending", "startedAt": None, "endedAt": None},
        {"id": "p2", "name": "P2", "status": "pending", "startedAt": None, "endedAt": None},
    ]
    store.save_plan(plan)

    stop = threading.Event()
    read_errors = []

    def reader():
        path = tmp_path / ".tracker" / "plan.json"
        while not stop.is_set():
            try:
                data = path.read_bytes()
            except OSError:
                continue
            if not data:
                continue
            try:
                obj = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as e:
                read_errors.append(str(e))
                continue
            if not isinstance(obj, dict):
                read_errors.append("plan.json was not a JSON object")
            time.sleep(0.001)

    reader_thread = threading.Thread(target=reader)
    reader_thread.start()

    statuses = ["pending", "active", "done"]

    def writer(i):
        phase_id = "p1" if i % 2 == 0 else "p2"
        for s in statuses:
            commands.set_phase(store, phase_id, s, now=NOW)

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    stop.set()
    reader_thread.join()

    assert read_errors == []

    final_plan = store.load_plan()
    assert isinstance(final_plan, dict)
    legal = {"pending", "active", "done"}
    for phase in final_plan["phases"]:
        assert phase["status"] in legal
    assert {p["id"] for p in final_plan["phases"]} == {"p1", "p2"}
