from metatrack.bindings import BINDINGS

EXPECTED_IDS = {
    "quit", "help", "refresh", "init", "event", "set", "check", "phase",
    "tokens", "import_tasks", "manifest", "app", "book", "studio", "feedback", "scrape", "sessions", "record", "topology",
    "move_next", "move_prev",
}


def test_bindings_command_ids_exact():
    assert set(BINDINGS.keys()) == EXPECTED_IDS


def test_bindings_no_command_id_plan():
    assert "plan" not in BINDINGS


def test_bindings_shape():
    for cmd_id, entry in BINDINGS.items():
        tui = entry.get("tui")
        assert isinstance(tui, tuple) and len(tui) > 0, cmd_id
        gui = entry.get("gui")
        assert isinstance(gui, dict), cmd_id
        assert gui.get("kind") in ("button", "accel", "listsel"), cmd_id
        assert "name" in gui, cmd_id


def test_bindings_matches_contract_exactly():
    expected = {
        "quit": {"tui": ("q",), "gui": {"kind": "accel", "name": "quit", "accel": "<Control-q>"}},
        "help": {"tui": ("?",), "gui": {"kind": "button", "name": "help"}},
        "refresh": {"tui": ("r",), "gui": {"kind": "button", "name": "refresh"}},
        "init": {"tui": ("i",), "gui": {"kind": "button", "name": "init"}},
        "event": {"tui": ("e",), "gui": {"kind": "button", "name": "event"}},
        "set": {"tui": ("b",), "gui": {"kind": "button", "name": "set"}},
        "check": {"tui": ("c",), "gui": {"kind": "button", "name": "check"}},
        "phase": {"tui": ("p",), "gui": {"kind": "button", "name": "phase"}},
        "tokens": {"tui": ("t",), "gui": {"kind": "button", "name": "tokens"}},
        "import_tasks": {"tui": ("m",), "gui": {"kind": "button", "name": "import_tasks"}},
        "manifest": {"tui": ("f",), "gui": {"kind": "button", "name": "manifest"}},
        "app": {"tui": ("u",), "gui": {"kind": "button", "name": "app"}},
        "book": {"tui": ("B",), "gui": {"kind": "button", "name": "book"}},
        "studio": {"tui": ("S",), "gui": {"kind": "button", "name": "studio"}},
        "feedback": {"tui": ("n",), "gui": {"kind": "button", "name": "feedback"}},
        "scrape": {"tui": ("T",), "gui": {"kind": "button", "name": "scrape"}},
        "sessions": {"tui": ("L",), "gui": {"kind": "button", "name": "sessions"}},
        "record": {"tui": ("R",), "gui": {"kind": "button", "name": "record"}},
        "topology": {"tui": ("H",), "gui": {"kind": "button", "name": "topology"}},
        "move_next": {"tui": ("j", "Down"), "gui": {"kind": "listsel", "name": "agents"}},
        "move_prev": {"tui": ("k", "Up"), "gui": {"kind": "listsel", "name": "agents"}},
    }
    assert BINDINGS == expected


def test_widget_commands_button_filter_helper():
    # TC-H12 compares buttons only; sanity check the filter logic here
    # since bindings.py owns the table that drives it.
    buttons = {cid for cid, e in BINDINGS.items() if e["gui"]["kind"] == "button"}
    accels = {cid for cid, e in BINDINGS.items() if e["gui"]["kind"] == "accel"}
    assert "quit" in accels
    assert "help" in buttons
    assert buttons & accels == set()


def test_topology_binding_is_h_and_a_button():
    assert BINDINGS["topology"] == {"tui": ("H",), "gui": {"kind": "button", "name": "topology"}}
    keys = [k for e in BINDINGS.values() for k in e["tui"]]
    assert len(keys) == len(set(keys))
