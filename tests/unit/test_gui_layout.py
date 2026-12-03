"""TC-H12: layout(snapshot) and Tk widget command names."""

from datetime import datetime, timezone

import pytest

from metatrack.bindings import BINDINGS
from metatrack.gui import build_window, layout, widget_commands
from metatrack.store import Store

UTC = timezone.utc
NOW = datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC)


def _sample_snapshot():
    return {
        "project": "Demo",
        "agents": [
            {
                "id": "api",
                "name": "API",
                "buildState": "running",
                "state": "running",
                "pct": 40,
                "lastMsg": "working",
            },
            {
                "id": "web",
                "name": "Web",
                "buildState": "done",
                "state": "done",
                "pct": 100,
                "lastMsg": "shipped",
            },
        ],
    }


def test_layout_rows_match_agent_ids():
    snap = _sample_snapshot()
    spec = layout(snap)
    assert [r["id"] for r in spec["rows"]] == ["api", "web"]
    assert spec["title"] == "Demo"
    assert spec["bindings"] is BINDINGS
    for row, agent in zip(spec["rows"], snap["agents"], strict=True):
        assert row["state"] == agent["buildState"]
        assert row["pct"] == agent["pct"]
        assert agent["name"] in row["label"]


@pytest.fixture()
def store(tmp_path):
    return Store(tmp_path)


def test_tc_h12_widget_commands_match_binding_buttons(store):
    expected_buttons = {
        entry["gui"]["name"]
        for entry in BINDINGS.values()
        if entry["gui"]["kind"] == "button"
    }
    root = build_window(store)
    root.withdraw()
    try:
        names = widget_commands(root)
        assert expected_buttons == {n for n in names if n in expected_buttons}
        assert "quit" in names
        assert "agents" not in names
    finally:
        root.destroy()