"""The one key/button table. TUI and GUI both read it. Do not add a second one."""

from __future__ import annotations

BINDINGS: dict[str, dict] = {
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
