from datetime import datetime, timezone

import pytest

from metatrack import commands
from metatrack.errors import InvalidTransition, NotFound, ValidationError
from metatrack.store import Store

UTC = timezone.utc
NOW = datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC)


@pytest.fixture()
def store(tmp_path):
    return Store(tmp_path)


def later(n):
    return datetime(2026, 12, 2, 0, 0, n, tzinfo=UTC)


# --- TC-H01 ----------------------------------------------------------


def test_init_project_creates_plan(store):
    result = commands.init_project(store, "Demo", force=False, now=NOW)
    assert result["project"] == "Demo"
    assert "snapshotHash" in result
    plan = store.load_plan()
    assert plan["project"] == "Demo"

    # hash is stable across repeated snapshots of the same state
    snap1 = commands.snapshot(store, now=NOW)
    snap2 = commands.snapshot(store, now=later(5))
    assert snap1["hash"] == snap2["hash"]


def test_init_project_force_replaces_plan_but_keeps_events(store):
    commands.init_project(store, "First", force=False, now=NOW)
    commands.record_event(store, "api", "start", None, "go", now=NOW)
    commands.init_project(store, "Second", force=True, now=later(1))
    plan = store.load_plan()
    assert plan["project"] == "Second"
    # events untouched
    events = store.read_events("api")
    assert len(events) == 1


def test_init_project_without_force_does_not_replace_existing(store):
    commands.init_project(store, "First", force=False, now=NOW)
    commands.init_project(store, "Second", force=False, now=later(1))
    plan = store.load_plan()
    assert plan["project"] == "First"


# --- TC-B01 ----------------------------------------------------------


def test_init_project_empty_name_raises(store):
    with pytest.raises(ValidationError) as exc:
        commands.init_project(store, "", force=False, now=NOW)
    assert exc.value.code == "empty_name"


def test_init_project_long_name_succeeds(store):
    name = "x" * 200
    result = commands.init_project(store, name, force=False, now=NOW)
    assert result["project"] == name


# --- TC-H03: set_task running then done ------------------------------


def test_set_task_running_then_done(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    plan = store.load_plan()
    plan["agents"].append({"id": "t1", "name": "T1", "role": "task", "model": "", "phase": "", "wave": None, "kind": "task", "owns": [], "desc": ""})
    store.save_plan(plan)

    r1 = commands.set_task(store, "t1", "running", "", now=NOW)
    events = store.read_events("t1")
    assert len(events) == 1
    assert events[0]["state"] == "start"
    snap = commands.snapshot(store, now=NOW)
    t1 = next(a for a in snap["agents"] if a["id"] == "t1")
    assert t1["buildState"] == "running"

    r2 = commands.set_task(store, "t1", "done", "", now=later(1))
    events = store.read_events("t1")
    assert len(events) == 2
    assert events[1]["state"] == "done"
    snap = commands.snapshot(store, now=later(1))
    t1 = next(a for a in snap["agents"] if a["id"] == "t1")
    assert t1["buildState"] == "done"


# --- TC-I04: set pending after done -> cannot_rewind --------------------


def test_set_task_pending_after_done_raises(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    plan = store.load_plan()
    plan["agents"].append({"id": "t1", "name": "T1", "role": "task", "model": "", "phase": "", "wave": None, "kind": "task", "owns": [], "desc": ""})
    store.save_plan(plan)
    commands.set_task(store, "t1", "done", "", now=NOW)
    before = store.read_events("t1")
    with pytest.raises(InvalidTransition) as exc:
        commands.set_task(store, "t1", "pending", "", now=later(1))
    assert exc.value.code == "cannot_rewind"
    after = store.read_events("t1")
    assert before == after


def test_set_task_pending_from_queued_is_noop(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    plan = store.load_plan()
    plan["agents"].append({"id": "t1", "name": "T1", "role": "task", "model": "", "phase": "", "wave": None, "kind": "task", "owns": [], "desc": ""})
    store.save_plan(plan)
    result = commands.set_task(store, "t1", "pending", "", now=NOW)
    assert result["event"] is None
    assert store.read_events("t1") == []


def test_set_task_pending_force_rewinds_started_task(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    plan = store.load_plan()
    plan["agents"].append({"id": "t1", "name": "T1", "role": "task", "model": "", "phase": "", "wave": None, "kind": "task", "owns": [], "desc": ""})
    store.save_plan(plan)
    commands.set_task(store, "t1", "done", "finished", now=NOW)

    result = commands.set_task(store, "t1", "pending", "retry", now=later(1), force=True)
    assert result["event"]["state"] == "reset"
    assert result["event"]["pct"] is None
    assert result["event"]["msg"] == "retry"

    snap = commands.snapshot(store, now=later(1))
    agent = next(a for a in snap["agents"] if a["id"] == "t1")
    assert agent["state"] == "queued"
    assert agent["pct"] is None
    assert agent["startedAt"] is None
    assert agent["endedAt"] is None


# --- TC-N12: set_task no plan / unknown id -------------------------------


def test_set_task_no_plan_raises(store):
    with pytest.raises(NotFound) as exc:
        commands.set_task(store, "t1", "running", "", now=NOW)
    assert exc.value.code == "no_plan"
    assert store.list_event_ids() == []


def test_set_task_unknown_id_raises(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    with pytest.raises(NotFound) as exc:
        commands.set_task(store, "nope", "running", "", now=NOW)
    assert exc.value.code == "unknown_task"
    assert store.list_event_ids() == []


# --- TC-H04 ------------------------------------------------------------


def test_record_check_happy(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    commands.record_check(store, "unit-core", "pass", "212 tests", now=NOW)
    checks = store.read_checks()
    assert len(checks) == 1
    assert checks[0]["name"] == "unit-core"
    assert checks[0]["status"] == "pass"


# --- TC-N06: bad check status / bad event state --------------------------


def test_record_check_bad_status_leaves_disk_unchanged(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    with pytest.raises(ValidationError) as exc:
        commands.record_check(store, "unit-core", "yes", "", now=NOW)
    assert exc.value.code == "bad_status"
    assert store.read_checks() == []


def test_record_event_bad_state_leaves_disk_unchanged(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    with pytest.raises(ValidationError) as exc:
        commands.record_event(store, "api", "pwned", None, "", now=NOW)
    assert exc.value.code == "bad_state"
    assert store.list_event_ids() == []


# --- TC-H05: phase active then done --------------------------------------


def test_set_phase_active_then_done(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    plan = store.load_plan()
    plan["phases"].append({"id": "p1", "name": "Build", "status": "pending", "startedAt": None, "endedAt": None})
    store.save_plan(plan)

    commands.set_phase(store, "p1", "active", now=NOW)
    plan = store.load_plan()
    phase = plan["phases"][0]
    assert phase["status"] == "active"
    started = phase["startedAt"]
    assert started is not None

    commands.set_phase(store, "p1", "active", now=later(5))
    plan = store.load_plan()
    assert plan["phases"][0]["startedAt"] == started  # not reset

    commands.set_phase(store, "p1", "done", now=later(10))
    plan = store.load_plan()
    phase = plan["phases"][0]
    assert phase["status"] == "done"
    assert phase["startedAt"] == started
    assert phase["endedAt"] is not None


def test_set_phase_unknown_raises(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    with pytest.raises(NotFound) as exc:
        commands.set_phase(store, "nope", "active", now=NOW)
    assert exc.value.code == "unknown_phase"


# --- TC-H08: import tasks ------------------------------------------------


def test_import_tasks_three(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    raw = {"tasks": [{"id": "t1", "title": "One"}, {"id": "t2", "title": "Two", "model": "sonnet"}, ["t3", "Three"]]}
    result = commands.import_tasks(store, raw, now=NOW)
    assert result["added"] == 3
    plan = store.load_plan()
    ids = {a["id"] for a in plan["agents"]}
    assert ids == {"t1", "t2", "t3"}
    t1 = next(a for a in plan["agents"] if a["id"] == "t1")
    assert t1["kind"] == "task"
    assert t1["model"] == ""


# --- TC-B07: import [] and one task --------------------------------------


def test_import_tasks_empty_raises(store):
    with pytest.raises(ValidationError) as exc:
        commands.import_tasks(store, [], now=NOW)
    assert exc.value.code == "empty_tasks"


def test_import_tasks_one(store):
    result = commands.import_tasks(store, [{"id": "t1", "title": "One"}], now=NOW)
    assert result["added"] == 1


# --- TC-B03: bad pct values -----------------------------------------------


@pytest.mark.parametrize("pct", [-1, 101, 50.5])
def test_record_event_bad_pct(store, pct):
    with pytest.raises(ValidationError) as exc:
        commands.record_event(store, "api", "progress", pct, "", now=NOW)
    assert exc.value.code == "bad_pct"


# --- TC-B04: message length boundaries ------------------------------------


def test_record_event_message_length_zero(store):
    result = commands.record_event(store, "api", "start", None, "", now=NOW)
    assert result["truncated"] is False
    assert result["event"]["msg"] == ""


def test_record_event_message_length_2000(store):
    msg = "x" * 2000
    result = commands.record_event(store, "api", "start", None, msg, now=NOW)
    assert result["truncated"] is False
    assert len(result["event"]["msg"]) == 2000


def test_record_event_message_length_2001_truncated(store):
    msg = "x" * 2001
    result = commands.record_event(store, "api", "start", None, msg, now=NOW)
    assert result["truncated"] is True
    assert len(result["event"]["msg"]) == 2000
    events = store.read_events("api")
    assert len(events[0]["msg"]) == 2000


# --- TC-B08: 2001 kept events -> agent_events returns 2000, newest ------


def test_agent_events_clamped_to_2000_newest(store):
    for i in range(2001):
        commands.record_event(store, "api", "progress", None, f"m{i}", now=NOW)
    result = commands.agent_events(store, "api")
    assert len(result["events"]) == 2000
    assert result["events"][-1]["msg"] == "m2000"
    assert result["events"][0]["msg"] == "m1"


def test_agent_events_limit_clamped_minimum_and_maximum(store):
    commands.record_event(store, "api", "start", None, "x", now=NOW)
    result = commands.agent_events(store, "api", limit=0)
    assert len(result["events"]) == 1  # clamped to 1
    result = commands.agent_events(store, "api", limit=999999)
    assert len(result["events"]) == 1  # clamped to 2000 but only 1 exists


# --- record_event pct rules (done/start) ----------------------------------


def test_record_event_done_forces_pct_100_even_with_none(store):
    result = commands.record_event(store, "api", "done", None, "", now=NOW)
    assert result["event"]["pct"] == 100


def test_record_event_start_with_none_stores_zero(store):
    result = commands.record_event(store, "api", "start", None, "", now=NOW)
    assert result["event"]["pct"] == 0


@pytest.mark.parametrize("state", ["progress", "blocked", "failed", "note"])
def test_record_event_none_pct_stores_null(store, state):
    result = commands.record_event(store, "api", state, None, "", now=NOW)
    assert result["event"]["pct"] is None


# --- TC-N11 (python half): set_app rejects javascript: urls --------------


def test_set_app_rejects_javascript_url(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    with pytest.raises(ValidationError) as exc:
        commands.set_app(store, "javascript:alert(1)", "", now=NOW)
    assert exc.value.code == "bad_url"
    plan = store.load_plan()
    assert plan["appUrl"] == ""


def test_set_app_accepts_https_url(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    result = commands.set_app(store, "https://example.test", "Example", now=NOW)
    assert result["appUrl"] == "https://example.test"
    assert result["appLabel"] == "Example"


def test_set_app_empty_url_clears(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    commands.set_app(store, "https://example.test", "Example", now=NOW)
    result = commands.set_app(store, "", "Cleared", now=later(1))
    assert result["appUrl"] == ""
    assert result["appLabel"] == "Cleared"


def test_set_app_label_too_long_raises(store):
    commands.init_project(store, "Demo", force=False, now=NOW)
    with pytest.raises(ValidationError) as exc:
        commands.set_app(store, "", "x" * 41, now=NOW)
    assert exc.value.code == "bad_url"


# --- TRACKER_CACHE_TTL picks the cache-write multiplier for snapshots ---


@pytest.mark.parametrize("ttl,expected", [(None, 0.8 + 0.6 * 2 * 2.0), ("5m", 0.8 + 0.6 * 2 * 1.25), ("1h", 0.8 + 0.6 * 2 * 2.0)])
def test_snapshot_cache_write_ttl_env(store, monkeypatch, ttl, expected):
    if ttl is None:
        monkeypatch.delenv("TRACKER_CACHE_TTL", raising=False)
    else:
        monkeypatch.setenv("TRACKER_CACHE_TTL", ttl)
    commands.record_event(store, "api", "start", None, "go", now=NOW)
    store.write_tokens({"agent": "api", "input": 1_000_000, "cacheWrite": 600_000, "cacheRead": 0, "output": 0, "model": "claude-sonnet-5-5"})
    snap = commands.snapshot(store, now=NOW)
    tok = next(a for a in snap["agents"] if a["id"] == "api")["tokens"]
    assert tok["estCostUsd"] == round(expected, 4)
