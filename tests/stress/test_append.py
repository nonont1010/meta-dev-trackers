import json
import threading

from metatrack import model
from metatrack.store import Store
from datetime import datetime, timezone

NOW = datetime(2026, 12, 2, 0, 0, 0, tzinfo=timezone.utc)


# --- TC-I02: 20 threads x 10 append_event -> 200 lines, each one JSON object --


def test_concurrent_append_event(tmp_path):
    store = Store(tmp_path)
    threads_n = 20
    per_thread = 10

    def worker(i):
        for j in range(per_thread):
            store.append_event(
                {
                    "t": model.timestr(NOW),
                    "agent": "api",
                    "state": "progress",
                    "pct": j,
                    "msg": f"thread {i} iter {j}",
                }
            )

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(threads_n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    path = tmp_path / ".tracker" / "events" / "api.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == threads_n * per_thread
    for line in lines:
        obj = json.loads(line)  # must not raise; must be one JSON object per line
        assert isinstance(obj, dict)

    events = store.read_events("api")
    assert len(events) == threads_n * per_thread
