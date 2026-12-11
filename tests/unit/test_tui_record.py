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


class _FakeScreen:
    """A curses screen that feeds scripted keys and draws nothing."""

    def __init__(self, keys):
        self._keys = iter(keys)

    def keypad(self, flag):
        pass

    def erase(self):
        pass

    def getmaxyx(self):
        return 24, 80

    def addnstr(self, *args):
        pass

    def refresh(self):
        pass

    def getch(self):
        return ord(next(self._keys))


def _run_tui_with_keys(monkeypatch, store, keys):
    import sys
    import types

    fake = types.ModuleType("curses")
    fake.KEY_DOWN, fake.KEY_UP = 258, 259
    fake.curs_set = lambda n: None
    fake.wrapper = lambda fn: fn(_FakeScreen(keys))
    monkeypatch.setitem(sys.modules, "curses", fake)
    return tui.run_tui(store)


def test_R_in_the_loop_starts_a_recording(tmp_path, monkeypatch):
    from metatrack import commands
    from metatrack.clock import system_now
    from metatrack.store import Store

    store = Store(tmp_path)
    commands.init_project(store, "Demo", force=False, now=system_now())
    assert _run_tui_with_keys(monkeypatch, store, "Rq") == 0
    assert commands.record_status(store, now=system_now())["recording"] is not None
