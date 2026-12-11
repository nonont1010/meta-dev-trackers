"""Terminal UI: pure frame/renderer plus curses loop in run_tui only."""

from __future__ import annotations

from datetime import datetime

from metatrack.bindings import BINDINGS
from metatrack.mcp import usage_line
from metatrack.model import seen_label, topology, tree_lines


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


def frame(snapshot: dict, *, selected: int, help_open: bool, panel: str = "",
          now: datetime | None = None, sessions: dict | None = None, status: str = "",
          rec_line: str = "") -> str:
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
        seen = seen_label(agent, now)
        lines.append(f"{marker} {aid} {state} {pct}" + (f" {seen}" if seen else ""))
        detail = usage_line(agent.get("mcp")) if idx == selected else ""
        if detail:
            lines.append(f"  {detail}")
    if panel == "book":
        lines.append("book")
    elif panel == "studio":
        lines.append("studio")
        if rec_line:
            lines.append(rec_line)
    elif panel == "feedback":
        for rec in snapshot.get("feedback") or []:
            lines.append(f"{rec.get('status', '')} {rec.get('text', '')}")
    elif panel == "topology":
        lines.append("hosts")
        lines.extend(tree_lines(topology(snapshot)) or ["(no hosts)"])
    elif panel == "sessions":
        lines.append("sessions (this project)")
        for row in (sessions or {}).get("sessions") or []:
            lines.append(
                f"{row.get('updatedAt', '')} {row.get('harness', '')} {row.get('session', '')} "
                f"{row.get('title', '')}".rstrip()
            )
        for err in (sessions or {}).get("errors") or []:
            lines.append(f"{err.get('harness', '')}: {err.get('code', '')}")
        lines.append("link: meta-track link ID --harness H --session S")
    if status:
        lines.append(status)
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
    if key in BINDINGS["scrape"]["tui"]:
        vs["action"] = "scrape"
        return vs

    if key in BINDINGS["record"]["tui"]:
        vs["action"] = "record"
        return vs

    for name in ("book", "studio", "feedback", "sessions", "topology"):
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
    from metatrack.errors import TrackerError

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
            now = system_now()
            action = view.pop("action", None)
            if action == "scrape":
                try:
                    res = commands.scrape(store, now=now)
                    view["status"] = (
                        f"scrape: {len(res['written'])} written, {len(res['unchanged'])} unchanged, "
                        f"{len(res['skipped'])} skipped"
                    )
                except TrackerError as exc:  # shown, not raised: the TUI keeps running
                    view["status"] = f"scrape: {exc}"
            if action == "record":
                try:
                    if commands.record_status(store, now=now)["recording"]:
                        commands.record_stop(store, now=now)
                        view["status"] = "recording stopped"
                    else:
                        res = commands.record_start(store, now=now)
                        view["status"] = f"recording {res['recording']['id']}"
                except TrackerError as exc:
                    view["status"] = f"record: {exc}"
            try:
                commands.record_tick(store, now=now)
            except Exception as exc:  # shown, not raised
                view["status"] = f"record: {exc}"
            sessions = None
            if view.get("panel") == "sessions":
                sessions = commands.list_sessions(store, here=True)
            snap = commands.snapshot(store, now=now)
            view["rows"] = len(snap.get("agents") or [])
            last = max(0, view["rows"] - 1)
            view["selected"] = min(int(view["selected"]), last)
            text = frame(
                snap,
                selected=int(view["selected"]),
                help_open=bool(view["help_open"]),
                panel=str(view.get("panel") or ""),
                now=now,
                sessions=sessions,
                status=str(view.get("status") or ""),
                rec_line=commands.record_status(store, now=now)["line"],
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