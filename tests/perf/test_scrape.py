"""TC-TX15. A 200 MB transcript scrapes in under 10 s with bounded memory."""

import json
import resource
import time
from datetime import datetime, timezone

from metatrack import commands
from metatrack.store import Store
from metatrack.transcripts import Homes

NOW = datetime(2026, 12, 3, tzinfo=timezone.utc)
TARGET = 200 * 1024 * 1024


def _rss_mib() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def test_tc_tx15_big_transcript(tmp_path):
    root = tmp_path / "root"
    (root / "logs").mkdir(parents=True)
    path = root / "logs" / "big.jsonl"
    pad = "x" * 8192  # realistic: turns carry kilobytes of text
    written = 0
    i = 0
    with open(path, "w", encoding="utf-8") as f:
        while written < TARGET:
            line = json.dumps({"step_index": i, "created_at": "2026-12-02T01:00:00Z", "model": "m",
                               "input_tokens": 3, "cache_read_tokens": 5, "output_tokens": 7,
                               "content": pad}) + "\n"
            f.write(line)
            written += len(line)
            i += 1

    store = Store(root)
    commands.init_project(store, "P", force=True, now=NOW)
    plan = store.load_plan()
    plan["agents"] = [{"id": "big", "transcript": "logs/big.jsonl"}]
    store.save_plan(plan)

    rss0 = _rss_mib()
    t0 = time.perf_counter()
    try:
        res = commands.scrape(store, homes=Homes(tmp_path / "agy", ()), now=NOW)
    finally:
        path.unlink()  # pytest keeps old tmp dirs, and /tmp may be RAM-backed
    elapsed = time.perf_counter() - t0
    grew = _rss_mib() - rss0

    assert res["written"] == ["big"]
    tok = json.loads((root / ".tracker" / "tokens" / "big.json").read_text())
    assert tok["turns"] == i and tok["input"] == 3 * i
    assert elapsed < 10, f"scrape took {elapsed:.1f}s"
    assert grew < 64, f"RSS grew {grew:.0f} MiB"
