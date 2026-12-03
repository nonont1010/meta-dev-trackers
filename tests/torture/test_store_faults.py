import os
import time
from datetime import datetime, timezone

import pytest

from metatrack import store as store_mod
from metatrack.errors import CorruptPlan, LockTimeout, StorageError
from metatrack.store import Store

NOW = datetime(2026, 12, 2, 0, 0, 0, tzinfo=timezone.utc)


# --- TC-F01: writer raises before replace -> previous bytes unchanged ----


def test_save_plan_replace_failure_leaves_previous_bytes(tmp_path, monkeypatch):
    store = Store(tmp_path)
    store.save_plan({"project": "First", "agents": [], "phases": []})
    plan_path = tmp_path / ".tracker" / "plan.json"
    before = plan_path.read_bytes()

    def boom(*args, **kwargs):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(store_mod.os, "replace", boom)

    with pytest.raises(StorageError) as exc:
        store.save_plan({"project": "Second", "agents": [], "phases": []})
    assert exc.value.code == "io_error"

    after = plan_path.read_bytes()
    assert before == after

    # no stray temp files left in the tracker dir after the failed attempt's cleanup
    tracker_dir = tmp_path / ".tracker"
    leftovers = [p for p in tracker_dir.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


# --- TC-F02: a temp file left beside plan.json is ignored on load --------


def test_load_plan_ignores_stray_temp_file(tmp_path):
    store = Store(tmp_path)
    store.save_plan({"project": "Real", "agents": [], "phases": []})
    tracker_dir = tmp_path / ".tracker"
    (tracker_dir / "plan.json.abc123.tmp").write_text('{"project": "Fake"}', encoding="utf-8")

    plan = store.load_plan()
    assert plan["project"] == "Real"


# --- TC-F03: held fresh lock times out; stale lock may be broken ----------


def test_lock_timeout_when_held_and_fresh(tmp_path):
    store = Store(tmp_path, lock_wait=0.3, lock_stale=30.0)
    tracker_dir = tmp_path / ".tracker"
    tracker_dir.mkdir(parents=True, exist_ok=True)
    lock_path = tracker_dir / ".lock"
    fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.close(fd)

    plan_path = tracker_dir / "plan.json"
    before = plan_path.read_bytes() if plan_path.exists() else None

    start = time.monotonic()
    with pytest.raises(LockTimeout) as exc:
        store.save_plan({"project": "Blocked", "agents": [], "phases": []})
    elapsed = time.monotonic() - start
    assert exc.value.code == "lock_timeout"
    assert elapsed < 20.0

    after = plan_path.read_bytes() if plan_path.exists() else None
    assert before == after


def test_fresh_lock_is_not_stolen_before_stale_threshold(tmp_path):
    store = Store(tmp_path, lock_wait=0.5, lock_stale=5.0)
    tracker_dir = tmp_path / ".tracker"
    tracker_dir.mkdir(parents=True, exist_ok=True)
    lock_path = tracker_dir / ".lock"
    fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.close(fd)

    # the lock is brand new (age ~0s), well under lock_stale=5s: must not be broken
    with pytest.raises(LockTimeout):
        store.save_plan({"project": "Blocked", "agents": [], "phases": []})
    assert lock_path.exists()


def test_stale_lock_is_broken_and_write_succeeds(tmp_path):
    store = Store(tmp_path, lock_wait=2.0, lock_stale=0.2)
    tracker_dir = tmp_path / ".tracker"
    tracker_dir.mkdir(parents=True, exist_ok=True)
    lock_path = tracker_dir / ".lock"
    fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.close(fd)
    old = time.time() - 10
    os.utime(str(lock_path), (old, old))

    store.save_plan({"project": "Unblocked", "agents": [], "phases": []})
    plan = store.load_plan()
    assert plan["project"] == "Unblocked"


# --- TC-F05: corrupt plan.json ------------------------------------------


def test_corrupt_plan_raises_and_is_not_overwritten(tmp_path):
    tracker_dir = tmp_path / ".tracker"
    tracker_dir.mkdir(parents=True, exist_ok=True)
    plan_path = tracker_dir / "plan.json"
    plan_path.write_text("{", encoding="utf-8")
    before = plan_path.read_bytes()

    store = Store(tmp_path)
    with pytest.raises(CorruptPlan) as exc:
        store.load_plan()
    assert exc.value.code == "corrupt_plan"

    after = plan_path.read_bytes()
    assert before == after
