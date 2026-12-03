"""Append-only sidekick log. Reads skip bad lines and never rewrite the file."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime

from metatrack import model
from metatrack.errors import NotFound, ValidationError
from metatrack.store import Store

_SURFACES = {"web", "cli", "tui", "gui"}
_VIEWPORT = re.compile(r"^[0-9]{2,5}x[0-9]{2,5}$")
_ORIGIN = re.compile(r"^http://(?:127\.0\.0\.1|\[::1\]):\d{1,5}$")
_LIST_CAP = 50


def allowed_origins(plan: dict | None) -> list[str]:
    raw = (plan or {}).get("previewOrigins") or []
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, str) and _ORIGIN.fullmatch(item)]


def _feedback_id(at: str, text: str, target: str, viewport: str) -> str:
    raw = f"{at}\n{text}\n{target}\n{viewport}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _validate(text: object, target: object, surface: object, viewport: object) -> tuple[str, str, str, str]:
    if not isinstance(text, str) or not (1 <= len(text) <= 2000):
        raise ValidationError("bad_text", "text must be 1..2000 characters")
    if target is None or target == "":
        target_s = ""
    elif isinstance(target, str) and len(target) <= 200:
        target_s = target
    else:
        raise ValidationError("bad_target", "target must be at most 200 characters")
    if surface not in _SURFACES:
        raise ValidationError("bad_surface", "surface must be web, cli, tui, or gui")
    if viewport is None or viewport == "":
        viewport_s = ""
    elif isinstance(viewport, str) and _VIEWPORT.fullmatch(viewport):
        viewport_s = viewport
    else:
        raise ValidationError("bad_viewport", "viewport must look like 1440x900")
    return text, target_s, str(surface), viewport_s


def derive(lines: list[dict]) -> list[dict]:
    by_id: dict[str, dict] = {}
    order: list[str] = []
    for index, obj in enumerate(lines):
        if not isinstance(obj, dict):
            continue
        fid = obj.get("id")
        op = obj.get("op")
        if not isinstance(fid, str) or op not in ("open", "ack"):
            continue
        if op == "open":
            if fid not in by_id:
                order.append(fid)
            by_id[fid] = {
                "id": fid,
                "status": "open",
                "at": obj.get("at") or "",
                "text": obj.get("text") or "",
                "target": obj.get("target") or "",
                "surface": obj.get("surface") or "",
                "viewport": obj.get("viewport") or "",
                "_seq": index,
            }
        elif fid in by_id:
            by_id[fid] = {**by_id[fid], "status": "ack", "ackAt": obj.get("at") or "", "_seq": index}
    rows = [by_id[fid] for fid in order]
    rows.sort(key=lambda row: (row.get("at") or "", row.get("_seq", 0)), reverse=True)
    cleaned = []
    for row in rows:
        item = {key: value for key, value in row.items() if key != "_seq"}
        cleaned.append(item)
    return cleaned


def snapshot_feedback(store: Store, *, limit: int = _LIST_CAP) -> list[dict]:
    """Newest derived records for the snapshot.

    `surface` stays in the jsonl line and in `list_feedback`. It is left out
    of the snapshot so a CLI add and a web post of the same text share a hash.
    """
    rows = derive(store.read_feedback())[: max(0, min(_LIST_CAP, limit))]
    projected = []
    for row in rows:
        projected.append(
            {
                "id": row["id"],
                "status": row["status"],
                "at": row["at"],
                "text": row["text"],
                "target": row["target"],
                "viewport": row["viewport"],
            }
        )
    return projected


def add_feedback(
    store: Store,
    text: str,
    *,
    target: str = "",
    surface: str = "cli",
    viewport: str = "",
    now: datetime,
) -> dict:
    text_s, target_s, surface_s, viewport_s = _validate(text, target, surface, viewport)
    at = model.timestr(now)
    record = {
        "id": _feedback_id(at, text_s, target_s, viewport_s),
        "op": "open",
        "at": at,
        "text": text_s,
        "target": target_s,
        "surface": surface_s,
        "viewport": viewport_s,
    }
    store.append_feedback(record)
    from metatrack.commands import snapshot

    snap = snapshot(store, now=now)
    return {"feedback": record, "snapshotHash": snap["hash"]}


def list_feedback(store: Store, *, status: str | None = None, limit: int = _LIST_CAP) -> dict:
    rows = derive(store.read_feedback())
    if status is not None:
        rows = [row for row in rows if row["status"] == status]
    cap = max(0, min(_LIST_CAP, limit))
    return {"feedback": rows[:cap]}


def ack_feedback(store: Store, feedback_id: str, *, now: datetime) -> dict:
    if not isinstance(feedback_id, str) or feedback_id == "":
        raise NotFound("unknown_feedback", "unknown feedback")
    known = {row["id"] for row in derive(store.read_feedback())}
    if feedback_id not in known:
        raise NotFound("unknown_feedback", f"unknown feedback {feedback_id}")
    record = {"id": feedback_id, "op": "ack", "at": model.timestr(now)}
    store.append_feedback(record)
    from metatrack.commands import snapshot

    snap = snapshot(store, now=now)
    return {"feedback": record, "snapshotHash": snap["hash"]}
