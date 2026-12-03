import shutil
from datetime import datetime, timezone
from pathlib import Path

from metatrack import model
from metatrack.store import Store

UTC = timezone.utc
NOW = datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC)

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "existing-tracker"


# --- existing-tracker fixture load ----------------------------------------


def test_load_existing_tracker_fixture(tmp_path):
    dest = tmp_path / "proj"
    shutil.copytree(FIXTURE_ROOT, dest)
    jsonl_path = dest / ".tracker" / "events" / "api.jsonl"
    before_bytes = jsonl_path.read_bytes()

    store = Store(dest)
    plan = store.load_plan()
    assert plan["project"] == "Existing"

    events = store.read_events("api")
    assert len(events) == 2  # the malformed line is skipped

    derived = model.derive_agent(events)
    assert derived["state"] == "running"
    assert derived["pct"] == 10

    after_bytes = jsonl_path.read_bytes()
    assert before_bytes == after_bytes


# --- TC-N07: truncated line between two good lines -------------------------


def test_read_events_skips_non_json_line(tmp_path):
    store = Store(tmp_path)
    events_dir = tmp_path / ".tracker" / "events"
    events_dir.mkdir(parents=True)
    path = events_dir / "api.jsonl"
    content = (
        '{"t":"2026-01-01T00:00:00.000Z","agent":"api","state":"start","pct":0,"msg":"a"}\n'
        "this is not json {{{\n"
        '{"t":"2026-01-01T00:00:01.000Z","agent":"api","state":"progress","pct":10,"msg":"b"}\n'
    )
    path.write_text(content, encoding="utf-8")
    before = path.read_bytes()

    events = store.read_events("api")
    assert len(events) == 2

    after = path.read_bytes()
    assert before == after


# --- TC-I01: two identical record_event calls --------------------------


def test_append_event_twice_is_not_idempotent(tmp_path):
    store = Store(tmp_path)
    event = {"t": model.timestr(NOW), "agent": "api", "state": "start", "pct": 0, "msg": "go"}
    store.append_event(event)
    store.append_event(event)
    events = store.read_events("api")
    assert len(events) == 2


# --- TC-I05: check pass then fail, same name ----------------------------


def test_write_check_last_write_wins(tmp_path):
    store = Store(tmp_path)
    store.write_check({"name": "unit-core", "status": "pass", "detail": "", "t": model.timestr(NOW)})
    store.write_check({"name": "unit-core", "status": "fail", "detail": "", "t": model.timestr(NOW)})
    checks = store.read_checks()
    assert len(checks) == 1
    assert checks[0]["status"] == "fail"


# --- misc store behavior --------------------------------------------------


def test_load_plan_missing_is_none(tmp_path):
    store = Store(tmp_path)
    assert store.load_plan() is None


def test_read_events_missing_file_is_empty(tmp_path):
    store = Store(tmp_path)
    assert store.read_events("nope") == []


def test_list_event_ids(tmp_path):
    store = Store(tmp_path)
    store.append_event({"t": model.timestr(NOW), "agent": "a", "state": "start", "pct": 0, "msg": ""})
    store.append_event({"t": model.timestr(NOW), "agent": "b", "state": "start", "pct": 0, "msg": ""})
    assert set(store.list_event_ids()) == {"a", "b"}


def test_read_tokens_last_write_wins(tmp_path):
    store = Store(tmp_path)
    store.write_tokens({"agent": "a", "input": 1, "cacheRead": 0, "output": 0, "contextUsed": 1, "model": "sonnet", "t": model.timestr(NOW)})
    store.write_tokens({"agent": "a", "input": 2, "cacheRead": 0, "output": 0, "contextUsed": 2, "model": "sonnet", "t": model.timestr(NOW)})
    tokens = store.read_tokens()
    assert len(tokens) == 1
    assert tokens[0]["input"] == 2
