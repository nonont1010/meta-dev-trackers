"""TC-LANE01. Phase rows plus unassigned."""

from metatrack.model import lanes


def test_tc_lane01_phases_and_unassigned():
    snapshot = {
        "phases": [
            {"id": "p1", "name": "One", "status": "active"},
            {"id": "p2", "name": "Two", "status": "pending"},
        ],
        "agents": [
            {"id": "a", "phase": "p1", "state": "running", "pct": 10},
            {"id": "b", "phase": "", "state": "queued", "pct": None},
        ],
    }
    rows = lanes(snapshot)
    assert [row["id"] for row in rows] == ["p1", "p2", "unassigned"]
    assert rows[0]["agents"] == [{"id": "a", "state": "running", "pct": 10}]
    assert rows[2]["agents"][0]["id"] == "b"
