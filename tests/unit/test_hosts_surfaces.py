import re
from pathlib import Path

from metatrack import gui, tui
from metatrack.model import topology, tree_lines

NOW = "2026-01-01T12:00:00.000Z"


def _snap():
    return {
        "project": "P", "serverTime": NOW,
        "hosts": [
            {"id": "box", "kind": "metal", "arch": "x86_64", "os": "linux", "lastSeen": NOW},
            {"id": "vm1", "kind": "vm", "arch": "aarch64", "os": "linux", "parent": "box",
             "remote": True, "lastSeen": "2026-01-01T10:00:00.000Z"},
        ],
        "agents": [
            {"id": "a1", "state": "running", "pct": 5, "host": "box"},
            {"id": "a2", "state": "done", "pct": 100, "host": "ghost"},
            {"id": "a3", "state": "queued", "pct": None},
        ],
    }


def test_tui_h_panel_shows_tree_lines():
    snap = _snap()
    out = tui.frame(snap, selected=0, help_open=False, panel="topology")
    for line in tree_lines(topology(snap)):
        assert line in out
    assert "\n  vm1 vm aarch64 linux remote quiet" in out
    vs = tui.apply_key({"rows": 3, "selected": 0}, "H")
    assert vs["panel"] == "topology"
    assert tui.apply_key(vs, "H")["panel"] == ""


def test_hosts_rows_nest():
    rows = gui.hosts_rows(_snap())
    by = {iid: (par, vals) for iid, par, vals in rows}
    assert by["box"][0] == "" and by["vm1"][0] == "box"
    assert by["vm1"][1][4:6] == ("yes", "yes")
    assert "unregistered" in by["ghost"][1][0]
    assert "unplaced" in by


def test_hosts_rows_cycle_terminates():
    snap = {"hosts": [{"id": "a", "kind": "vm", "parent": "b"}, {"id": "b", "kind": "vm", "parent": "a"}],
            "agents": []}
    rows = gui.hosts_rows(snap)
    assert sorted(r[0] for r in rows) == ["a", "b"]


def test_index_html_hosts_panel_static():
    html = (Path(gui.__file__).parent / "resources" / "index.html").read_text(encoding="utf-8")
    assert 'id="hosts"' in html
    start = html.index("function hostTree")
    end = html.index("function render(snap)")
    assert "innerHTML" not in html[start:end]
    assert "renderHosts(snap)" in html
