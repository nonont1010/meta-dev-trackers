"""Wave E step 4: T and L in the TUI, the seen label shared by TUI and GUI."""

from datetime import datetime, timezone

from metatrack import gui, model
from metatrack.tui import apply_key, frame

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
SNAP = {
    "project": "Demo",
    "agents": [
        {"id": "api", "state": "running", "pct": 10, "lastSeen": "2026-12-04T11:40:00.000Z"},
        {"id": "web", "state": "running", "pct": 20, "lastSeen": "2026-12-04T11:57:00.000Z"},
        {"id": "doc", "state": "done", "pct": 100, "lastSeen": "2026-12-02T12:00:00.000Z"},
        {"id": "new", "state": "queued", "pct": None},
    ],
}


def test_seen_label():
    a = {r["id"]: r for r in SNAP["agents"]}
    assert model.seen_label(a["api"], NOW) == "seen 20m quiet"
    assert model.seen_label(a["web"], NOW) == "seen 3m"
    assert model.seen_label(a["doc"], NOW) == "seen 2d"
    assert model.seen_label(a["new"], NOW) == ""
    assert model.seen_label(a["web"], None) == ""
    assert model.seen_label({"lastSeen": "junk"}, NOW) == ""
    assert model.seen_label({"lastSeen": "2026-12-04T12:00:30.000Z"}, NOW) == "seen 0s"


def test_frame_shows_seen_and_quiet():
    out = frame(SNAP, selected=0, help_open=False, now=NOW)
    assert "> api running 10 seen 20m quiet" in out
    assert "  web running 20 seen 3m" in out and "web running 20 seen 3m quiet" not in out
    assert "  new queued -" in out.splitlines()


def test_t_requests_scrape_and_l_toggles_sessions():
    vs = apply_key({"selected": 0, "help_open": False, "rows": 4}, "T")
    assert vs["action"] == "scrape"
    vs = apply_key({"selected": 0, "help_open": False, "rows": 4}, "L")
    assert vs["panel"] == "sessions"
    assert apply_key(vs, "L")["panel"] == ""


def test_sessions_panel_and_status():
    sessions = {
        "sessions": [{"harness": "claude", "session": "c1", "title": "", "updatedAt": "2026-12-04T11:00:00.000Z"}],
        "errors": [{"harness": "antigravity", "code": "db_locked"}],
    }
    out = frame(SNAP, selected=0, help_open=False, panel="sessions", sessions=sessions,
                status="scrape: 1 written, 0 unchanged, 2 skipped")
    assert "2026-12-04T11:00:00.000Z claude c1" in out
    assert "antigravity: db_locked" in out
    assert "meta-track link ID" in out
    assert out.splitlines()[-1] == "scrape: 1 written, 0 unchanged, 2 skipped"


def test_gui_layout_seen():
    rows = {r["id"]: r for r in gui.layout(SNAP, NOW)["rows"]}
    assert rows["api"]["seen"] == "seen 20m quiet"
    assert gui.layout(SNAP)["rows"][0]["seen"] == ""


def test_web_page_has_scrape_and_sessions():
    from pathlib import Path

    page = (Path(__file__).resolve().parents[2] / "src" / "metatrack" / "resources" / "index.html").read_text()
    for needle in ('id="scrape"', 'id="sessions"', '"/api/scrape"', '"/api/sessions?here=1"', '"/api/link"',
                   "<th>seen</th>", "function seenLabel("):
        assert needle in page, needle
    assert "innerHTML" not in page
