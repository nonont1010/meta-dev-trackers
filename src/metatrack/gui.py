"""Tk desktop adapter. Uses BINDINGS and commands; no second binding table."""

from __future__ import annotations

from typing import TYPE_CHECKING

from metatrack.bindings import BINDINGS
from metatrack.mcp import usage_line
from metatrack.model import seen_label, topology

if TYPE_CHECKING:
    from metatrack.store import Store


def layout(snapshot: dict, now=None) -> dict:
    title = snapshot.get("project") or "(no plan)"
    mix = (snapshot.get("studio") or {}).get("mix") or {}
    if mix:
        title = f"{title}  mix {mix.get('melody')}/{mix.get('drone')} @{mix.get('tempo')}"
    rows = []
    for agent in snapshot.get("agents", []):
        name = agent.get("name") or agent.get("id", "")
        last = agent.get("lastMsg") or ""
        label = f"{name}  {last}".strip() if last else name
        rows.append(
            {
                "id": agent["id"],
                "state": agent.get("buildState", agent.get("state", "")),
                "pct": agent.get("pct"),
                "label": label,
                "seen": seen_label(agent, now),
                "mcp": usage_line(agent.get("mcp")),
            }
        )
    return {"title": title, "rows": rows, "bindings": BINDINGS}


def hosts_rows(snapshot: dict) -> list[tuple[str, str, tuple]]:
    """(iid, parent_iid, values) per host, parents before children. Pure.
    values = (label, kind, arch, os, remote, quiet, agents). Cycle-safe: topology()
    breaks cycles and a visited set guards the walk."""
    rows: list[tuple[str, str, tuple]] = []
    seen: set[str] = set()
    stack = [(n, "") for n in reversed(topology(snapshot))]
    while stack:
        node, parent = stack.pop()
        iid = str(node["host"])
        if iid in seen:
            continue
        seen.add(iid)
        if node.get("unplaced"):
            values = (iid, "", "", "", "", "", ", ".join(str(a.get("id")) for a in node.get("agents") or []))
        else:
            name = iid + ("" if node.get("registered") else " (unregistered)")
            values = (
                name, node.get("kind", ""), node.get("arch", ""), node.get("os", ""),
                "yes" if node.get("remote") else "", "yes" if node.get("quiet") else "",
                ", ".join(str(a.get("id")) for a in node.get("agents") or []),
            )
        rows.append((iid, parent, values))
        stack.extend((c, iid) for c in reversed(node.get("children") or []))
    return rows


def widget_commands(root) -> set[str]:
    names: set[str] = set()

    def walk(w) -> None:
        cmd = getattr(w, "metatrack_cmd", None)
        if cmd:
            names.add(cmd)
        for child in w.winfo_children():
            walk(child)

    walk(root)
    return names


def build_window(store: Store):
    import tkinter as tk
    from tkinter import messagebox, simpledialog

    from metatrack import commands
    from metatrack.clock import system_now

    root = tk.Tk()
    root.title("meta-track")

    title_var = tk.StringVar()
    tk.Label(root, textvariable=title_var, font=("", 14, "bold")).pack(
        anchor="w", padx=8, pady=(8, 4)
    )

    list_frame = tk.Frame(root)
    list_frame.pack(fill="both", expand=True, padx=8, pady=4)
    agent_list = tk.Listbox(list_frame, height=12, exportselection=False)
    agent_list.pack(side="left", fill="both", expand=True)
    scroll = tk.Scrollbar(list_frame, command=agent_list.yview)
    scroll.pack(side="right", fill="y")
    agent_list.configure(yscrollcommand=scroll.set)

    detail_var = tk.StringVar()
    detail_label = tk.Label(root, textvariable=detail_var, anchor="w")
    detail_label.pack(fill="x", padx=8)
    root.metatrack_detail = detail_var  # type: ignore[attr-defined]

    btn_frame = tk.Frame(root)
    btn_frame.pack(fill="x", padx=8, pady=4)

    rec_var = tk.StringVar()
    tk.Label(root, textvariable=rec_var, anchor="w").pack(fill="x", padx=8)

    mcp_lines: list[str] = []
    agent_list.bind("<<ListboxSelect>>", lambda e: show_detail())
    root.metatrack_show_detail = lambda: show_detail()  # type: ignore[attr-defined]

    def refresh_view() -> None:
        now = system_now()
        try:
            commands.record_tick(store, now=now)
            rec_var.set(commands.record_status(store, now=now)["line"])
        except Exception as exc:  # shown, not raised
            rec_var.set(f"record: {exc}")
        snap = commands.snapshot(store, now=now)
        spec = layout(snap, now)
        title_var.set(spec["title"])
        agent_list.delete(0, "end")
        for row in spec["rows"]:
            pct = row["pct"]
            pct_s = "" if pct is None else f"{pct}%"
            line = f"{row['id']}  {row['state']}  {pct_s}  {row['seen']}  {row['label']}".strip()
            agent_list.insert("end", line)
        mcp_lines.clear()
        mcp_lines.extend(row["mcp"] for row in spec["rows"])
        show_detail()

    def show_detail(_event=None) -> None:
        sel = agent_list.curselection()
        idx = int(sel[0]) if sel else -1
        detail_var.set(mcp_lines[idx] if 0 <= idx < len(mcp_lines) else "")

    def selected_agent_id() -> str | None:
        sel = agent_list.curselection()
        if not sel:
            return None
        snap = commands.snapshot(store, now=system_now())
        agents = snap.get("agents", [])
        idx = int(sel[0])
        if idx < 0 or idx >= len(agents):
            return None
        return agents[idx]["id"]

    def on_refresh() -> None:
        refresh_view()

    def on_quit(_event=None) -> None:
        root.destroy()

    def on_help() -> None:
        lines = ["Keys:"]
        for cmd_id, entry in BINDINGS.items():
            keys = ", ".join(entry["tui"])
            lines.append(f"  {keys}  {cmd_id}")
        messagebox.showinfo("Help", "\n".join(lines))

    def on_init() -> None:
        name = simpledialog.askstring("Init project", "Project name:", parent=root)
        if not name:
            return
        force = messagebox.askyesno("Init project", "Replace existing plan if present?")
        try:
            commands.init_project(store, name, force=force, now=system_now())
            refresh_view()
        except Exception as exc:
            messagebox.showerror("Init", str(exc))

    def on_event() -> None:
        aid = selected_agent_id()
        if not aid:
            messagebox.showwarning("Event", "Select an agent first.")
            return
        state = simpledialog.askstring("Event", "State:", parent=root)
        if not state:
            return
        pct_s = simpledialog.askstring("Event", "Pct (empty for default):", parent=root)
        msg = simpledialog.askstring("Event", "Message:", parent=root) or ""
        pct = None
        if pct_s and pct_s.strip():
            try:
                pct = int(pct_s.strip())
            except ValueError:
                messagebox.showerror("Event", "Pct must be an integer.")
                return
        try:
            commands.record_event(
                store, aid, state, pct, msg, now=system_now()
            )
            refresh_view()
        except Exception as exc:
            messagebox.showerror("Event", str(exc))

    def on_set() -> None:
        aid = selected_agent_id()
        if not aid:
            messagebox.showwarning("Set task", "Select an agent first.")
            return
        state = simpledialog.askstring("Set task", "State:", parent=root)
        if not state:
            return
        note = simpledialog.askstring("Set task", "Note:", parent=root) or ""
        try:
            commands.set_task(store, aid, state, note, now=system_now())
            refresh_view()
        except Exception as exc:
            messagebox.showerror("Set task", str(exc))

    def on_check() -> None:
        name = simpledialog.askstring("Check", "Name:", parent=root)
        if not name:
            return
        status = simpledialog.askstring("Check", "Status:", parent=root)
        if not status:
            return
        detail = simpledialog.askstring("Check", "Detail:", parent=root) or ""
        try:
            commands.record_check(store, name, status, detail, now=system_now())
            refresh_view()
        except Exception as exc:
            messagebox.showerror("Check", str(exc))

    def on_phase() -> None:
        pid = simpledialog.askstring("Phase", "Phase id:", parent=root)
        if not pid:
            return
        status = simpledialog.askstring("Phase", "Status:", parent=root)
        if not status:
            return
        try:
            commands.set_phase(store, pid, status, now=system_now())
            refresh_view()
        except Exception as exc:
            messagebox.showerror("Phase", str(exc))

    def on_tokens() -> None:
        aid = selected_agent_id()
        if not aid:
            messagebox.showwarning("Tokens", "Select an agent first.")
            return
        inp = simpledialog.askinteger("Tokens", "Input tokens:", parent=root)
        if inp is None:
            return
        cache = simpledialog.askinteger("Tokens", "Cache read:", parent=root)
        if cache is None:
            return
        out = simpledialog.askinteger("Tokens", "Output tokens:", parent=root)
        if out is None:
            return
        ctx_s = simpledialog.askstring("Tokens", "Context used (optional):", parent=root)
        model_name = simpledialog.askstring("Tokens", "Model:", parent=root) or ""
        ctx = int(ctx_s) if ctx_s and ctx_s.strip() else None
        try:
            commands.record_tokens(
                store, aid, inp, cache, out, ctx, model_name, now=system_now()
            )
            refresh_view()
        except Exception as exc:
            messagebox.showerror("Tokens", str(exc))

    def on_import_tasks() -> None:
        path = simpledialog.askstring("Import tasks", "Path to tasks JSON:", parent=root)
        if not path:
            return
        try:
            import json
            from pathlib import Path

            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            commands.import_tasks(store, raw, now=system_now())
            refresh_view()
        except Exception as exc:
            messagebox.showerror("Import tasks", str(exc))

    def on_manifest() -> None:
        path = simpledialog.askstring("Manifest", "Path to manifest file:", parent=root)
        if not path:
            return
        try:
            from pathlib import Path

            text = Path(path).read_text(encoding="utf-8")
            commands.apply_manifest(store, text, phase_overrides={}, now=system_now())
            refresh_view()
        except Exception as exc:
            messagebox.showerror("Manifest", str(exc))

    def on_book() -> None:
        try:
            data = commands.list_docs(store)
            lines = [f"{row['path']}  {row['title']}" for row in data.get("docs", [])]
            messagebox.showinfo("Book", "\n".join(lines) or "(no documents)")
        except Exception as exc:
            messagebox.showerror("Book", str(exc))

    def on_studio() -> None:
        try:
            snap = commands.snapshot(store, now=system_now())
            mix = (snap.get("studio") or {}).get("mix") or {}
            presets = commands.list_presets(store)
            names = ", ".join(row.get("name", "") for row in presets.get("presets", [])) or "(none)"
            messagebox.showinfo(
                "Studio",
                f"melody {mix.get('melody')} drone {mix.get('drone')} tempo {mix.get('tempo')}\npresets: {names}\n"
                + commands.record_status(store, now=system_now())["line"],
            )
        except Exception as exc:
            messagebox.showerror("Studio", str(exc))

    def on_record() -> None:
        now = system_now()
        try:
            if commands.record_status(store, now=now)["recording"]:
                commands.record_stop(store, now=now)
            else:
                commands.record_start(store, now=now)
        except Exception as exc:
            messagebox.showerror("Record", str(exc))
        refresh_view()

    def on_feedback() -> None:
        try:
            data = commands.list_feedback(store, status="open")
            lines = [f"{row['id']}  {row['text']}" for row in data.get("feedback", [])]
            messagebox.showinfo("Tell the agents", "\n".join(lines) or "(no open comments)")
        except Exception as exc:
            messagebox.showerror("Tell the agents", str(exc))

    def on_app() -> None:
        url = simpledialog.askstring("App URL", "URL (- to clear):", parent=root)
        if url is None:
            return
        label = simpledialog.askstring("App URL", "Label:", parent=root) or ""
        try:
            commands.set_app(store, url, label, now=system_now())
            refresh_view()
        except Exception as exc:
            messagebox.showerror("App URL", str(exc))

    def on_scrape() -> None:
        try:
            res = commands.scrape(store, now=system_now())
        except Exception as exc:
            messagebox.showerror("Scrape", str(exc))
            return
        refresh_view()
        lines = [f"written: {', '.join(res['written']) or '-'}",
                 f"unchanged: {', '.join(res['unchanged']) or '-'}"]
        lines += [f"skipped {row['id']}: {row['reason']}" for row in res["skipped"]]
        messagebox.showinfo("Scrape", "\n".join(lines))

    def on_sessions() -> None:
        aid = selected_agent_id()
        data = commands.list_sessions(store, here=True)
        win = tk.Toplevel(root)
        win.title("Sessions in this project")
        box = tk.Listbox(win, width=90, height=14, exportselection=False)
        box.pack(fill="both", expand=True, padx=8, pady=4)
        rows = data.get("sessions", [])
        for row in rows:
            box.insert("end", f"{row['updatedAt']}  {row['harness']}  {row['session']}  {row['title']}")
        for err in data.get("errors", []):
            box.insert("end", f"{err['harness']}: {err['code']}")

        def link() -> None:
            sel = box.curselection()
            if not aid or not sel or int(sel[0]) >= len(rows):
                messagebox.showwarning("Link", "Select an agent in the main window and a session here.",
                                       parent=win)
                return
            row = rows[int(sel[0])]
            try:
                commands.link_session(store, aid, row["harness"], row["session"], now=system_now())
            except Exception as exc:
                messagebox.showerror("Link", str(exc), parent=win)
                return
            win.destroy()
            refresh_view()

        label = f"link to {aid}" if aid else "link (select an agent first)"
        tk.Button(win, text=label, command=link).pack(side="left", padx=8, pady=4)
        tk.Button(win, text="close", command=win.destroy).pack(side="right", padx=8, pady=4)

    def on_topology() -> None:
        from tkinter import ttk

        win = tk.Toplevel(root)
        win.title("hosts")
        cols = ("kind", "arch", "os", "remote", "quiet", "agents")
        tree = ttk.Treeview(win, columns=cols, height=14)
        tree.heading("#0", text="host")
        for c in cols:
            tree.heading(c, text=c)
            tree.column(c, width=90)
        tree.pack(fill="both", expand=True, padx=8, pady=4)
        win.metatrack_tree = tree  # type: ignore[attr-defined]

        def fill() -> None:
            tree.delete(*tree.get_children())
            snap = commands.snapshot(store, now=system_now())
            for iid, parent, values in hosts_rows(snap):
                tree.insert(parent, "end", iid=iid, text=values[0], values=values[1:], open=True)

        fill()
        tk.Button(win, text="refresh", command=fill).pack(side="left", padx=8, pady=4)
        tk.Button(win, text="close", command=win.destroy).pack(side="right", padx=8, pady=4)

    handlers = {
        "topology": on_topology,
        "help": on_help,
        "refresh": on_refresh,
        "init": on_init,
        "event": on_event,
        "set": on_set,
        "check": on_check,
        "phase": on_phase,
        "tokens": on_tokens,
        "import_tasks": on_import_tasks,
        "manifest": on_manifest,
        "app": on_app,
        "book": on_book,
        "studio": on_studio,
        "feedback": on_feedback,
        "scrape": on_scrape,
        "sessions": on_sessions,
        "record": on_record,
    }

    for cmd_id, entry in BINDINGS.items():
        gui = entry["gui"]
        kind = gui["kind"]
        name = gui["name"]
        if kind == "button":
            btn = tk.Button(btn_frame, text=name, command=handlers[name])
            btn.pack(side="left", padx=2, pady=2)
            btn.metatrack_cmd = name  # type: ignore[attr-defined]
        elif kind == "accel":
            root.bind(gui["accel"], on_quit)
            root.metatrack_cmd = name  # type: ignore[attr-defined]

    root._metatrack_refresh = refresh_view  # type: ignore[attr-defined]
    refresh_view()
    return root


def run_gui(store: Store) -> None:
    root = build_window(store)

    def tick() -> None:
        if not root.winfo_exists():
            return
        refresh = getattr(root, "_metatrack_refresh", None)
        if refresh:
            refresh()
        root.after(1000, tick)

    root.after(1000, tick)
    root.mainloop()