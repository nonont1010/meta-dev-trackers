"""Mutating and read commands. Every surface calls these, never Store directly."""

from __future__ import annotations

import os
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path, PurePosixPath

from metatrack import docs as docs_book
from metatrack import mcp as mcp_mod
from metatrack import feedback, loc, model, recording, studio, transcripts
from metatrack.errors import InvalidTransition, NotFound, PathEscape, ValidationError
from metatrack.store import Store, resolve_artifact

_MEDIA_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp")


def _validate_pct(pct: object) -> int | None:
    if pct is None:
        return None
    if isinstance(pct, bool) or not isinstance(pct, int):
        raise ValidationError("bad_pct", f"pct must be an int 0..100, got {pct!r}")
    if pct < 0 or pct > 100:
        raise ValidationError("bad_pct", f"pct out of range: {pct}")
    return pct


def init_project(store: Store, name: str, *, force: bool, now: datetime) -> dict:
    if force:
        plan = model.new_plan(name, now)
        store.save_plan(plan)
    else:
        existing = store.load_plan()
        if existing is None:
            plan = model.new_plan(name, now)
            store.save_plan(plan)
        else:
            plan = existing
    snap = snapshot(store, now=now)
    return {
        "project": plan.get("project"),
        "path": str(store.root / ".tracker" / "plan.json"),
        "snapshotHash": snap["hash"],
    }


def discover_mcp(root, environ: Mapping[str, str] | None = None) -> dict:
    """Read-only: MCP servers configured on this machine for `root`."""
    return mcp_mod.discover(root, environ=os.environ if environ is None else environ)


def validate_harness(harness: object) -> str | None:
    if harness is None:
        return None
    if harness not in mcp_mod.MCP_HARNESSES:
        raise ValidationError("bad_harness", f"harness must be one of {', '.join(mcp_mod.MCP_HARNESSES)}")
    return harness


def local_harness(explicit: str | None = None, environ: Mapping[str, str] | None = None) -> str | None:
    """The harness this process stamps on events: --harness, else TRACKER_HARNESS,
    else `claude` when CLAUDECODE=1."""
    env = os.environ if environ is None else environ
    if explicit is not None:
        return validate_harness(explicit)
    if env.get("TRACKER_HARNESS"):
        return validate_harness(env["TRACKER_HARNESS"])
    return "claude" if env.get("CLAUDECODE") == "1" else None


def record_event(store: Store, agent_id: str, state: str, pct: int | None, msg: str, *, now: datetime,
                 host: str | None = None, harness: str | None = None) -> dict:
    model.validate_id(agent_id, field="agent")
    if host is not None:
        model.validate_id(host, field="host")
    validate_harness(harness)
    if state not in model.EVENT_STATES:
        raise ValidationError("bad_state", f"unknown event state {state!r}")

    if state == "done":
        stored_pct = 100
    elif state == "start":
        stored_pct = 0 if pct is None else _validate_pct(pct)
    else:
        stored_pct = _validate_pct(pct)

    if msg is None:
        msg = ""
    truncated = False
    if len(msg) > 2000:
        msg = msg[:2000]
        truncated = True

    event = {"t": model.timestr(now), "agent": agent_id, "state": state, "pct": stored_pct, "msg": msg}
    if host is not None:
        event["host"] = host
    if harness is not None:
        event["harness"] = harness
    store.append_event(event)
    snap = snapshot(store, now=now)
    return {"event": event, "truncated": truncated, "snapshotHash": snap["hash"]}


def set_task(store: Store, task_id: str, state: str, note: str, *, now: datetime,
             host: str | None = None, harness: str | None = None, force: bool = False) -> dict:
    validate_harness(harness)
    plan = store.load_plan()
    if plan is None:
        raise NotFound("no_plan", "no plan exists")
    agents = plan.get("agents", []) or []
    agent = next((a for a in agents if a.get("id") == task_id), None)
    if agent is None:
        raise NotFound("unknown_task", f"unknown task id {task_id!r}")

    if state == "pending":
        events = store.read_events(task_id)
        derived = model.derive_agent(events)
        if derived["state"] != "queued":
            if not force:
                raise InvalidTransition("cannot_rewind", "cannot rewind a started task")
            result = record_event(store, task_id, "reset", None, note or "", now=now, host=host,
                                  harness=harness)
            return {"event": result["event"], "snapshotHash": result["snapshotHash"]}
        snap = snapshot(store, now=now)
        return {"event": None, "snapshotHash": snap["hash"]}
    if state == "running":
        result = record_event(store, task_id, "start", 0, note or "", now=now, host=host,
                              harness=harness)
    elif state == "done":
        result = record_event(store, task_id, "done", 100, note or "", now=now, host=host,
                              harness=harness)
    elif state == "failed":
        result = record_event(store, task_id, "failed", None, note or "", now=now, host=host,
                              harness=harness)
    else:
        raise ValidationError("bad_state", f"unknown set state {state!r}")

    return {"event": result["event"], "snapshotHash": result["snapshotHash"]}


def record_check(store: Store, name: str, status: str, detail: str, *, now: datetime) -> dict:
    model.validate_id(name, field="name")
    if status not in model.CHECK_STATUSES:
        raise ValidationError("bad_status", f"unknown check status {status!r}")
    check = {"name": name, "status": status, "detail": detail or "", "t": model.timestr(now)}
    store.write_check(check)
    snap = snapshot(store, now=now)
    return {"check": check, "snapshotHash": snap["hash"]}


def set_phase(store: Store, phase_id: str, status: str, *, now: datetime) -> dict:
    plan = store.load_plan()
    phases = (plan or {}).get("phases", []) or []
    phase = next((p for p in phases if p.get("id") == phase_id), None)
    if phase is None:
        raise NotFound("unknown_phase", f"unknown phase {phase_id!r}")
    if status not in model.PHASE_STATUSES:
        raise ValidationError("bad_status", f"unknown phase status {status!r}")

    if status == "active" and not phase.get("startedAt"):
        phase["startedAt"] = model.timestr(now)
    if status == "done":
        if not phase.get("startedAt"):
            phase["startedAt"] = model.timestr(now)
        phase["endedAt"] = model.timestr(now)
    phase["status"] = status

    store.save_plan(plan)
    snap = snapshot(store, now=now)
    return {"phase": phase, "snapshotHash": snap["hash"]}


def record_tokens(
    store: Store,
    agent_id: str,
    input_tokens: int,
    cache_read: int,
    output_tokens: int,
    context_used: int | None,
    model_name: str,
    *,
    now: datetime,
) -> dict:
    model.validate_id(agent_id, field="agent")
    for val in (input_tokens, cache_read, output_tokens):
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            raise ValidationError("bad_number", "token counts must be non-negative integers")
    if context_used is not None and (isinstance(context_used, bool) or not isinstance(context_used, int) or context_used < 0):
        raise ValidationError("bad_number", "contextUsed must be a non-negative integer")

    ctx = context_used if context_used is not None else (input_tokens + cache_read)
    sample = {
        "agent": agent_id,
        "input": input_tokens,
        "cacheRead": cache_read,
        "output": output_tokens,
        "contextUsed": ctx,
        "model": model_name or "",
        "source": "manual",
        "t": model.timestr(now),
    }
    store.write_tokens(sample)
    snap = snapshot(store, now=now)
    return {"sample": sample, "snapshotHash": snap["hash"]}


def import_tasks(store: Store, raw: object, *, now: datetime) -> dict:
    tasks = model.normalize_tasks(raw)
    plan = store.load_plan()
    if plan is None:
        plan = model.new_plan("tasks", now)

    plan.setdefault("agents", [])
    existing_ids = {a.get("id") for a in plan["agents"]}
    added = 0
    for t in tasks:
        if t["id"] in existing_ids:
            continue
        agent = {
            "id": t["id"],
            "name": t["title"] or t["id"],
            "role": "task",
            "model": t.get("model") or "",
            "phase": "",
            "wave": None,
            "kind": "task",
            "owns": [],
            "desc": "",
        }
        for key in ("host", "target"):
            if t.get(key):
                agent[key] = t[key]
        plan["agents"].append(agent)
        existing_ids.add(t["id"])
        added += 1

    store.save_plan(plan)
    snap = snapshot(store, now=now)
    return {"added": added, "snapshotHash": snap["hash"]}


def set_app(store: Store, url: str, label: str, *, now: datetime) -> dict:
    if label is None:
        label = ""
    if len(label) > 40:
        raise ValidationError("bad_url", "label must be 40 characters or fewer")

    plan = store.load_plan()
    if plan is None:
        plan = {
            "project": "",
            "tagline": "",
            "startedAt": model.timestr(now),
            "appUrl": "",
            "appLabel": "",
            "targets": [],
            "phases": [],
            "agents": [],
        }

    if url == "":
        plan["appUrl"] = ""
        plan["appLabel"] = label
    else:
        if model.safe_href(url) is None:
            raise ValidationError("bad_url", f"url rejected: {url!r}")
        plan["appUrl"] = url
        plan["appLabel"] = label

    store.save_plan(plan)
    snap = snapshot(store, now=now)
    return {"appUrl": plan["appUrl"], "appLabel": plan["appLabel"], "snapshotHash": snap["hash"]}


def apply_manifest(
    store: Store,
    text: str,
    *,
    phase_overrides: dict[str, str],
    now: datetime,
    out_dir: str = "docs/swarm/prompts",
) -> dict:
    prior = store.load_plan()
    plan, prompts = model.compile_manifest(
        text, root=str(store.root), prior=prior, phase_overrides=phase_overrides or {}, now=now
    )

    out_rel = PurePosixPath(out_dir)
    if out_rel.is_absolute() or ".." in out_rel.parts:
        raise PathEscape("path_escape", f"out_dir escapes root: {out_dir!r}")

    store.root.mkdir(parents=True, exist_ok=True)
    root_real = store.root.resolve()
    written = []
    staged = []
    for path, body in prompts:
        filename = PurePosixPath(path).name
        dest_rel = out_rel / filename
        dest_abs = store.root / dest_rel
        normalized = Path(os.path.normpath(str(dest_abs)))
        try:
            normalized.relative_to(root_real)
        except ValueError:
            raise PathEscape("path_escape", f"prompt path escapes root: {dest_rel}")
        staged.append((dest_abs, body, dest_rel))

    store.save_plan(plan)

    for dest_abs, body, dest_rel in staged:
        dest_abs.parent.mkdir(parents=True, exist_ok=True)
        dest_abs.write_text(body, encoding="utf-8")
        written.append(dest_rel.as_posix())

    snap = snapshot(store, now=now)
    return {"plan": plan, "prompts": written, "snapshotHash": snap["hash"]}


def _list_media(root: Path, subdirs: list[str], exts: tuple[str, ...] | None) -> list[dict]:
    items = []
    for sub in subdirs:
        base = root / sub
        if not base.exists() or not base.is_dir():
            continue
        for p in base.rglob("*"):
            try:
                if not p.is_file():
                    continue
            except OSError:
                continue
            if exts is not None and p.suffix.lower() not in exts:
                continue
            try:
                rel = p.relative_to(root).as_posix()
            except ValueError:
                continue
            if resolve_artifact(root, rel) is None:
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            items.append({"path": rel, "name": p.name, "size": st.st_size, "mtime": st.st_mtime})
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items[:100]


def snapshot(store: Store, *, now: datetime) -> dict:
    plan = store.load_plan()

    ids = set(store.list_event_ids())
    loc_by_id: dict[str, int] = {}
    if plan:
        for a in plan.get("agents", []) or []:
            aid = a.get("id")
            if aid:
                ids.add(aid)
                loc_by_id[aid] = loc.count_loc(store.root, a.get("owns") or [])

    events_by_id = {aid: store.read_events(aid) for aid in ids}
    checks = store.read_checks()
    tokens = store.read_tokens()

    gallery = _list_media(store.root, ["out/shots", "out/previews"], _MEDIA_EXTS)
    artifacts = _list_media(store.root, ["dist"], None)

    snap = model.reduce_snapshot(
        plan,
        events_by_id,
        checks,
        tokens,
        now=now,
        gallery=gallery,
        artifacts=artifacts,
        loc_by_id=loc_by_id,
        root=str(store.root),
        feedback=feedback.snapshot_feedback(store),
        hosts=store.read_hosts(),
        cache_write_mult=model.cache_write_multiplier(os.environ.get("TRACKER_CACHE_TTL")),
    )
    snap["studio"] = {
        "mix": studio.mix_from_snapshot(snap),
        "presetCount": studio.preset_count(store),
        "recording": recording.snapshot_summary(store),
    }
    snap["hash"] = ""
    snap["hash"] = model.canonical_hash(snap)
    return snap


def list_docs(store: Store) -> dict:
    return docs_book.list_docs(store)


def read_doc(store: Store, rel: str) -> dict:
    return docs_book.read_doc(store, rel)


def list_presets(store: Store) -> dict:
    return studio.list_presets(store)


def save_preset(store: Store, preset: dict, *, now: datetime) -> dict:
    result = studio.save_preset(store, preset, now=now)
    result["snapshotHash"] = snapshot(store, now=now)["hash"]
    return result


def delete_preset(store: Store, name: str, *, now: datetime) -> dict:
    result = studio.delete_preset(store, name, now=now)
    result["snapshotHash"] = snapshot(store, now=now)["hash"]
    return result


def add_feedback(
    store: Store,
    text: str,
    *,
    target: str = "",
    surface: str = "cli",
    viewport: str = "",
    now: datetime,
) -> dict:
    return feedback.add_feedback(
        store, text, target=target, surface=surface, viewport=viewport, now=now
    )


def list_feedback(store: Store, *, status: str | None = None, limit: int = 50) -> dict:
    return feedback.list_feedback(store, status=status, limit=limit)


def ack_feedback(store: Store, feedback_id: str, *, now: datetime) -> dict:
    return feedback.ack_feedback(store, feedback_id, now=now)


play_allowed = studio.play_allowed
mix_from_snapshot = studio.mix_from_snapshot
lanes = model.lanes


def agent_events(store: Store, agent_id: str, *, limit: int = 2000) -> dict:
    model.validate_id(agent_id, field="agent")
    limit = max(1, min(2000, limit))
    events = store.read_events(agent_id)
    return {"id": agent_id, "events": events[-limit:]}


def scrape(
    store: Store,
    *,
    agent_id: str | None = None,
    force: bool = False,
    homes: transcripts.Homes | None = None,
    now: datetime,
) -> dict:
    """Wave E. Transcript token counts into tokens/<id>.json. See transcripts.scrape."""
    if homes is None:
        homes = transcripts.homes_from_env(os.environ)
    return transcripts.scrape(store, agent_id=agent_id, force=force, homes=homes, now=now)


def list_sessions(
    store: Store, *, here: bool = False, limit: int = 50, homes: transcripts.Homes | None = None
) -> dict:
    """Wave E. Recent harness sessions; see transcripts.list_sessions."""
    if homes is None:
        homes = transcripts.homes_from_env(os.environ)
    return transcripts.list_sessions(homes=homes, root=store.root, here=here, limit=limit)


def scrape_links(store: Store, *, agent_id: str | None = None) -> dict:
    """Wave F step 5. Links and stored-sample sources for a remote scraper."""
    return transcripts.scrape_links(store, agent_id=agent_id)


def accept_scrape_samples(store: Store, samples: object, *, force: bool = False, now: datetime) -> dict:
    """Wave F step 5. Token counts parsed on a remote host; same rules as scrape."""
    return transcripts.accept_samples(store, samples, force=force, now=now)


def link_session(store: Store, agent_id: str, harness: str, session: str, *, now: datetime) -> dict:
    """Wave E. Set harness and session on a plan agent."""
    return transcripts.link_session(store, agent_id, harness, session, now=now)


def host_facts(environ: Mapping[str, str] | None = None) -> dict:
    """This machine's detected facts and default id. Reads only; writes nothing."""
    from metatrack.hosts import LocalProbe, default_host_id, detect_host

    probe = LocalProbe(os.environ if environ is None else environ)
    return {"id": default_host_id(probe), "host": detect_host(probe)}


def local_host_id(environ: Mapping[str, str] | None = None) -> str | None:
    """The id this machine stamps on events: TRACKER_HOST or a valid short hostname."""
    from metatrack.hosts import LocalProbe, default_host_id

    return default_host_id(LocalProbe(os.environ if environ is None else environ))


def register_host(store: Store, host: dict, *, remote: bool, via: str, now: datetime) -> dict:
    """Validate and write one host record (last write wins). `label` and
    `parent` carry over from the existing record when the new one omits them."""
    from metatrack import hosts as hosts_mod

    if via not in hosts_mod.VIAS:
        raise ValidationError("bad_host", f"via must be one of {', '.join(hosts_mod.VIAS)}")
    record = hosts_mod.validate_host_record(host)
    old = next((h for h in store.read_hosts() if h["id"] == record["id"]), None)
    if old:
        if not (isinstance(host, Mapping) and "mcp" in host):
            record["mcp"] = old.get("mcp") or []
        if not (isinstance(host, Mapping) and host.get("label")):
            record["label"] = old.get("label") or ""
        if not (isinstance(host, Mapping) and "parent" in host):
            record["parent"] = old.get("parent")
    record.update({"remote": bool(remote), "via": via, "t": model.timestr(now)})
    store.write_host(record)
    return {"host": record, "snapshotHash": snapshot(store, now=now)["hash"]}


def add_host(store: Store, host_id: str, kind: str, *, parent: str | None, label: str, now: datetime) -> dict:
    """A hand-made node such as a `cloud` group. An existing record keeps its
    detected facts; only kind, parent, and label change."""
    if kind not in ("cloud", "metal", "vm", "container"):
        raise ValidationError("bad_host", "kind must be cloud, metal, vm, or container")
    old = next((h for h in store.read_hosts() if h.get("id") == host_id), None)
    base = dict(old) if old else {"id": host_id}
    base.update({"id": host_id, "kind": kind, "parent": parent, "label": label or ""})
    return register_host(store, base, remote=bool(old and old.get("remote")),
                         via=(old or {}).get("via") or "local", now=now)


def remove_host(store: Store, host_id: str, *, now: datetime) -> dict:
    """Delete one record. Its children keep their parent and show as orphans."""
    if not store.delete_host(host_id):
        raise NotFound("unknown_host", f"unknown host {host_id!r}")
    return {"removed": host_id, "snapshotHash": snapshot(store, now=now)["hash"]}


def local_host_record(*, as_id: str | None, parent: str | None, label: str | None,
                      environ: Mapping[str, str] | None = None, probe=None,
                      root=None) -> tuple[dict, str]:
    """This machine's host record and its `via` for a local write. Reads only.
    Client mode posts the same record; the server then sets `via` itself."""
    from metatrack.hosts import LocalProbe, detect_host, resolve_host_id

    env = os.environ if environ is None else environ
    probe = probe or LocalProbe(env)
    host = {"id": resolve_host_id(probe, as_id), **detect_host(probe)}
    parent = parent or probe.env("TRACKER_PARENT_HOST") or None
    if parent is not None:
        host["parent"] = parent
    if label:
        host["label"] = label
    if root is not None:
        host["mcp"] = mcp_mod.discover(root, environ=env)["servers"]
    via = "shared-fs" if parent and host["kind"] in ("container", "vm", "wsl") else "local"
    return host, via


def register_local_host(store: Store, *, as_id: str | None, parent: str | None, label: str | None,
                        now: datetime, environ: Mapping[str, str] | None = None, probe=None,
                        root=None) -> dict:
    """Detect this machine and register it. A container or VM with a parent
    (from --parent or TRACKER_PARENT_HOST) writes through a shared mount."""
    host, via = local_host_record(as_id=as_id, parent=parent, label=label, environ=environ, probe=probe,
                                  root=root)
    return register_host(store, host, remote=False, via=via, now=now)


def scan_host(store: Store, *, parent: str | None = None, runner=None, now: datetime) -> dict:
    """Opt-in inventory: register running containers and VMs as children."""
    from metatrack import hosts as hosts_mod

    parent = parent or local_host_id()
    if parent is None:
        raise ValidationError("bad_host", "no parent host: pass --parent ID or set TRACKER_HOST")
    found = hosts_mod.scan_host(runner or hosts_mod.SubprocessRunner(), parent=parent, now=now)
    ids = [register_host(store, h, remote=False, via="local", now=now)["host"]["id"]
           for h in found["hosts"]]
    return {"hosts": ids, "errors": found["errors"], "snapshotHash": snapshot(store, now=now)["hash"]}


# -- recording (Wave G, spec/06-recording) -----------------------------------
# Start, stop and delete change the snapshot (studio.recording), so they
# return snapshotHash like the other mutations. Appends do not change it.


def _with_hash(store: Store, result: dict, now: datetime) -> dict:
    result["snapshotHash"] = snapshot(store, now=now)["hash"]
    return result


def record_start(store: Store, *, label: str = "", now: datetime) -> dict:
    return _with_hash(store, recording.start(store, label=label, now=now), now)


def record_stop(store: Store, rec_id: str | None = None, *, now: datetime) -> dict:
    return _with_hash(store, recording.stop(store, rec_id, now=now), now)


def record_delete(store: Store, rec_id: str, *, now: datetime) -> dict:
    return _with_hash(store, recording.delete(store, rec_id, now=now), now)


def record_tick(store: Store, *, now: datetime) -> dict | None:
    return recording.tick(store, now=now, snapshot_fn=lambda: snapshot(store, now=now))


def record_status(store: Store, *, now: datetime) -> dict:
    meta = recording.active(store)
    return {"recording": meta, "line": recording.status_line(meta, now=now)}


list_recordings = recording.list_recordings
get_recording = recording.get
recording_config = recording.read_config
set_recording_config = recording.set_config
append_audio = recording.append_audio
append_shot = recording.append_shot


def record_export(
    store: Store,
    rec_id: str,
    out_path: str | Path | None = None,
    *,
    source: str = "auto",
    force: bool = False,
    ffmpeg_bin: str | None = None,
) -> dict:
    from metatrack import mp4

    dest = Path(out_path) if out_path is not None else (Path.cwd() / f"{rec_id}.mp4")
    return mp4.export_mp4(store, rec_id, dest, source=source, force=force, ffmpeg_bin=ffmpeg_bin)
