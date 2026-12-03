"""Terminal UI: pure frame/renderer plus curses loop in run_tui only."""

from __future__ import annotations

from metatrack.bindings import BINDINGS


def _pct_str(pct: object) -> str:
    if pct is None:
        return "-"
    return str(pct)


def _help_text() -> str:
    lines: list[str] = []
    for cmd_id, entry in BINDINGS.items():
        keys = " ".join(entry["tui"])
        lines.append(f"{cmd_id}: {keys}")
    return "\n".join(lines)


def _all_tui_keys() -> set[str]:
    keys: set[str] = set()
    for entry in BINDINGS.values():
        keys.update(entry.get("tui", ()))
    return keys


def frame(snapshot: dict, *, selected: int, help_open: bool, panel: str = "") -> str:
    lines: list[str] = []
    project = snapshot.get("project") or ""
    lines.append(str(project))
    mix = (snapshot.get("studio") or {}).get("mix") or {}
    if mix:
        lines.append(
            f"mix melody {mix.get('melody')} drone {mix.get('drone')} tempo {mix.get('tempo')}"
        )
    agents = snapshot.get("agents") or []
    for idx, agent in enumerate(agents):
        marker = ">" if idx == selected else " "
        aid = agent.get("id", "")
        state = agent.get("state", "")
        pct = _pct_str(agent.get("pct"))
        lines.append(f"{marker} {aid} {state} {pct}")
    if panel == "book":
        lines.append("book")
    elif panel == "studio":
        lines.append("studio")
    elif panel == "feedback":
        for rec in snapshot.get("feedback") or []:
            lines.append(f"{rec.get('status', '')} {rec.get('text', '')}")
    if help_open:
        if lines:
            lines.append("")
        lines.append(_help_text())
    return "\n".join(lines)


def apply_key(view_state: dict, key: str) -> dict:
    vs = dict(view_state)
    rows = int(vs.get("rows", 0))
    selected = int(vs.get("selected", 0))
    help_open = bool(vs.get("help_open", False))

    help_keys = BINDINGS["help"]["tui"]
    if key in help_keys:
        vs["help_open"] = not help_open
        return vs

    if key in BINDINGS["move_next"]["tui"]:
        last = max(0, rows - 1)
        vs["selected"] = min(selected + 1, last)
        return vs

    if key in BINDINGS["move_prev"]["tui"]:
        vs["selected"] = max(selected - 1, 0)
        return vs

    panel = vs.get("panel") or ""
    for name in ("book", "studio", "feedback"):
        if key in BINDINGS[name]["tui"]:
            vs["panel"] = "" if panel == name else name
            return vs

    vs.setdefault("selected", selected)
    vs.setdefault("help_open", help_open)
    vs.setdefault("rows", rows)
    return vs


def run_tui(store) -> int:
    import curses

    from metatrack import commands
    from metatrack.clock import system_now

    def _key_name(ch: int) -> str:
        if ch == curses.KEY_DOWN:
            return "Down"
        if ch == curses.KEY_UP:
            return "Up"
        if 32 <= ch < 127:
            return chr(ch)
        return ""

    def _loop(stdscr) -> int:
        curses.curs_set(0)
        stdscr.keypad(True)
        view: dict = {"selected": 0, "help_open": False, "rows": 0}
        while True:
            snap = commands.snapshot(store, now=system_now())
            view["rows"] = len(snap.get("agents") or [])
            last = max(0, view["rows"] - 1)
            view["selected"] = min(int(view["selected"]), last)
            text = frame(
                snap,
                selected=int(view["selected"]),
                help_open=bool(view["help_open"]),
                panel=str(view.get("panel") or ""),
            )
            stdscr.erase()
            height, width = stdscr.getmaxyx()
            for row, line in enumerate(text.splitlines()[: height - 1]):
                stdscr.addnstr(row, 0, line, width - 1)
            stdscr.refresh()
            ch = stdscr.getch()
            key = _key_name(ch)
            if key in BINDINGS["quit"]["tui"]:
                return 0
            if key in _all_tui_keys():
                view = apply_key(view, key)

    return curses.wrapper(_loop)