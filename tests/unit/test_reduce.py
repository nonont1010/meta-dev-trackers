from datetime import datetime, timezone

from metatrack import model

UTC = timezone.utc
NOW = datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC)


def _ev(t, state, pct, msg="", agent="a"):
    return {"t": t, "agent": agent, "state": state, "pct": pct, "msg": msg}


# --- TC-H02 ----------------------------------------------------------


def test_derive_agent_happy_path_done():
    events = [
        _ev("2026-01-01T00:00:00.000Z", "start", None, "go"),
        _ev("2026-01-01T00:00:01.000Z", "progress", 40, "mid"),
        _ev("2026-01-01T00:00:02.000Z", "note", None, "just a note"),
        _ev("2026-01-01T00:00:03.000Z", "done", None, "finished"),
    ]
    derived = model.derive_agent(events)
    assert derived["state"] == "done"
    assert derived["pct"] == 100
    # the note did not change state away from "done"
    assert derived["lastMsg"] == "finished"
    assert derived["eventCount"] == 4


# --- TC-B02 ------------------------------------------------------------


def test_derive_agent_start_null_pct_becomes_zero():
    events = [_ev("2026-01-01T00:00:00.000Z", "start", None)]
    derived = model.derive_agent(events)
    assert derived["pct"] == 0
    assert derived["state"] == "running"


def test_derive_agent_done_null_pct_becomes_100():
    events = [
        _ev("2026-01-01T00:00:00.000Z", "start", None),
        _ev("2026-01-01T00:00:01.000Z", "done", None),
    ]
    derived = model.derive_agent(events)
    assert derived["pct"] == 100


def test_derive_agent_progress_pct_zero_and_hundred():
    events = [
        _ev("2026-01-01T00:00:00.000Z", "start", None),
        _ev("2026-01-01T00:00:01.000Z", "progress", 0),
    ]
    assert model.derive_agent(events)["pct"] == 0

    events = [
        _ev("2026-01-01T00:00:00.000Z", "start", None),
        _ev("2026-01-01T00:00:01.000Z", "progress", 100),
    ]
    assert model.derive_agent(events)["pct"] == 100


def test_derive_agent_only_notes_is_running_null_pct():
    events = [_ev("2026-01-01T00:00:00.000Z", "note", None, "hi")]
    derived = model.derive_agent(events)
    assert derived["state"] == "running"
    assert derived["pct"] is None


def test_derive_agent_no_events_is_queued():
    derived = model.derive_agent([])
    assert derived["state"] == "queued"
    assert derived["pct"] is None
    assert derived["eventCount"] == 0


# --- TC-H09: snapshot keys, hash ignores serverTime ---------------------

SNAPSHOT_KEYS = {
    "serverTime", "hash", "project", "tagline", "startedAt", "appUrl", "appLabel",
    "targets", "phases", "agents", "counts", "progress", "feed", "checks",
    "gallery", "artifacts", "tokenSummary", "hasPlan", "root",
    "feedback", "studio", "hosts",
}


def _basic_plan():
    return {
        "project": "Demo",
        "tagline": "",
        "startedAt": model.timestr(NOW),
        "appUrl": "",
        "appLabel": "",
        "targets": [["core", "Core"]],
        "phases": [],
        "agents": [{"id": "a", "name": "A", "role": "backend", "model": "sonnet", "phase": "p1", "wave": 1, "kind": "agent", "owns": [], "desc": ""}],
    }


def test_snapshot_has_exact_keys():
    snap = model.reduce_snapshot(
        _basic_plan(), {}, [], [], now=NOW, gallery=[], artifacts=[], loc_by_id={}, root="/tmp/x"
    )
    assert set(snap.keys()) == SNAPSHOT_KEYS


def test_snapshot_hash_ignores_server_time():
    plan = _basic_plan()
    snap1 = model.reduce_snapshot(plan, {}, [], [], now=NOW, gallery=[], artifacts=[], loc_by_id={}, root="/tmp/x")
    later = datetime(2026, 12, 2, 1, 0, 0, tzinfo=UTC)
    snap2 = model.reduce_snapshot(plan, {}, [], [], now=later, gallery=[], artifacts=[], loc_by_id={}, root="/tmp/x")
    assert snap1["serverTime"] != snap2["serverTime"]
    assert snap1["hash"] == snap2["hash"]


def test_snapshot_hash_changes_when_agents_change():
    plan1 = _basic_plan()
    plan2 = _basic_plan()
    plan2["agents"][0]["name"] = "Different"
    snap1 = model.reduce_snapshot(plan1, {}, [], [], now=NOW, gallery=[], artifacts=[], loc_by_id={}, root="/tmp/x")
    snap2 = model.reduce_snapshot(plan2, {}, [], [], now=NOW, gallery=[], artifacts=[], loc_by_id={}, root="/tmp/x")
    assert snap1["hash"] != snap2["hash"]


# --- TC-B09: feed capped at 120, newest first ---------------------------


def test_feed_capped_at_120_newest_first():
    events_a = [_ev(f"2026-01-01T00:{m:02d}:00.000Z", "progress", m, agent="a") for m in range(60)]
    events_b = [_ev(f"2026-01-01T00:{m:02d}:30.000Z", "progress", m, agent="b") for m in range(61)]
    events_by_id = {"a": events_a, "b": events_b}
    snap = model.reduce_snapshot(None, events_by_id, [], [], now=NOW, gallery=[], artifacts=[], loc_by_id={}, root="/tmp/x")
    assert len(snap["feed"]) == 120
    times = [e["t"] for e in snap["feed"]]
    assert times == sorted(times, reverse=True)
    # newest overall is agent b's last event (00:60:30 doesn't exist; latest by string compare)
    assert snap["feed"][0]["t"] >= snap["feed"][-1]["t"]


# --- TC-F04: event for an id not in the plan ----------------------------


def test_unplanned_agent_in_snapshot():
    events_by_id = {"ghost": [_ev("2026-01-01T00:00:00.000Z", "start", None, agent="ghost")]}
    snap = model.reduce_snapshot(None, events_by_id, [], [], now=NOW, gallery=[], artifacts=[], loc_by_id={}, root="/tmp/x")
    ghost = next(a for a in snap["agents"] if a["id"] == "ghost")
    assert ghost["inPlan"] is False
    assert ghost["role"] == "unplanned"
    assert ghost["kind"] == "agent"


def test_counts_and_progress_empty():
    snap = model.reduce_snapshot(None, {}, [], [], now=NOW, gallery=[], artifacts=[], loc_by_id={}, root="/tmp/x")
    assert snap["counts"] == {"queued": 0, "running": 0, "done": 0, "blocked": 0, "failed": 0}
    assert snap["progress"] == 0.0
