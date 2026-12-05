from metatrack import tui


def test_R_sets_record_action():
    vs = tui.apply_key({"rows": 0, "selected": 0}, "R")
    assert vs["action"] == "record"


def test_studio_panel_shows_status_line():
    snap = {"project": "P", "agents": []}
    text = tui.frame(snap, selected=0, help_open=False, panel="studio", rec_line="rec rec-1 00:00:01")
    assert "rec rec-1 00:00:01" in text
    assert "rec rec-1" not in tui.frame(snap, selected=0, help_open=False, panel="", rec_line="rec rec-1")


def test_help_lists_record():
    assert "record: R" in tui.frame({"project": "P"}, selected=0, help_open=True)
