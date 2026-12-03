"""TC-H14: load `tests/fixtures/existing-tracker/` (swarm shape) and
confirm the snapshot sees the agent without rewriting the jsonl.
"""

from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path

from metatrack import commands
from metatrack.store import Store

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "existing-tracker"
NOW = datetime(2026, 12, 2, 15, 0, 0, tzinfo=timezone.utc)


def test_tc_h14_existing_tracker_loads_running_pct_10_two_events_no_rewrite(tmp_path):
    dest = tmp_path / "root"
    shutil.copytree(FIXTURE, dest)
    jsonl_path = dest / ".tracker" / "events" / "api.jsonl"
    before_bytes = jsonl_path.read_bytes()

    store = Store(dest)
    snap = commands.snapshot(store, now=NOW)

    assert snap["project"] == "Existing"
    agent = next(a for a in snap["agents"] if a["id"] == "api")
    assert agent["state"] == "running"
    assert agent["buildState"] == "running"
    assert agent["pct"] == 10
    assert agent["eventCount"] == 2  # the non-JSON middle line is skipped, not kept

    # Reading must not rewrite the jsonl: same bytes, same mtime-insensitive content.
    after_bytes = jsonl_path.read_bytes()
    assert after_bytes == before_bytes

    # Read again to be sure a second pass is still non-mutating.
    commands.snapshot(store, now=NOW)
    assert jsonl_path.read_bytes() == before_bytes
