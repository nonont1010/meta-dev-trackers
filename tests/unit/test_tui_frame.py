import sys

from metatrack.bindings import BINDINGS
from metatrack.tui import apply_key, frame

SNAPSHOT = {
    "project": "Demo",
    "agents": [
        {"id": "alpha", "state": "running", "pct": 25},
        {"id": "beta", "state": "done", "pct": 100},
        {"id": "gamma", "state": "queued", "pct": None},
    ],
}


def _view(rows: int = 3, selected: int = 0, help_open: bool = False) -> dict:
    return {"selected": selected, "help_open": help_open, "rows": rows}


def test_import_does_not_load_curses():
    sys.modules.pop("metatrack.tui", None)
    import metatrack.tui  # noqa: F401

    assert "curses" not in sys.modules


def test_frame_lists_agents_and_selected_marker():
    out = frame(SNAPSHOT, selected=1, help_open=False)
    assert SNAPSHOT["project"] in out
    for agent in SNAPSHOT["agents"]:
        assert agent["id"] in out
        assert agent["state"] in out
    assert "> beta" in out
    assert "> alpha" not in out
    assert "> gamma" not in out


def test_frame_help_lists_every_tui_key():
    out = frame(SNAPSHOT, selected=0, help_open=True)
    for entry in BINDINGS.values():
        for key in entry["tui"]:
            assert key in out


def test_apply_key_j_k_stop_at_ends():
    vs = _view(rows=3, selected=0)
    vs = apply_key(vs, "j")
    assert vs["selected"] == 1
    vs = apply_key(vs, "j")
    assert vs["selected"] == 2
    vs = apply_key(vs, "j")
    assert vs["selected"] == 2

    vs = apply_key(vs, "k")
    assert vs["selected"] == 1
    vs = apply_key(vs, "k")
    assert vs["selected"] == 0
    vs = apply_key(vs, "k")
    assert vs["selected"] == 0


def test_apply_key_down_up_match_j_k():
    vs = _view(rows=3, selected=0)
    vs = apply_key(vs, "Down")
    assert vs["selected"] == 1
    vs = apply_key(vs, "Up")
    assert vs["selected"] == 0


def test_apply_key_question_toggles_help():
    vs = _view()
    assert vs["help_open"] is False
    vs = apply_key(vs, "?")
    assert vs["help_open"] is True
    vs = apply_key(vs, "?")
    assert vs["help_open"] is False