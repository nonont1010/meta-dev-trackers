"""Wave G: studio recording (spec/06-recording/spec.md).

Audio chunks and page shots arrive from the web page; state frames are
sampled by `tick`. Every limit lives in `.tracker/recording.json` and has a
default. A recording stops itself when it reaches a limit, and nothing is
written past a limit.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Callable

from metatrack.errors import InvalidTransition, NotFound, ValidationError
from metatrack.model import ID_RE, parse_time, timestr
from metatrack.store import Store

KiB = 1024
MiB = 1024 * KiB
GiB = 1024 * MiB

DEFAULTS: dict = {
    "maxDurationSec": 86400,
    "maxBytes": 512 * MiB,
    "maxTotalBytes": 4 * GiB,
    "audio": True,
    "audioBitrate": 32000,
    "chunkSec": 10,
    "states": True,
    "stateEverySec": 60,
    "shots": False,
    "shotEverySec": 60,
    "shotMaxWidth": 1280,
    "shotQuality": 0.6,
    "shotMaxBytes": 1 * MiB,
}

# key -> (kind, lo, hi); kind is "int", "bool" or "float"
BOUNDS: dict = {
    "maxDurationSec": ("int", 60, 604800),
    "maxBytes": ("int", 1 * MiB, 16 * GiB),
    "maxTotalBytes": ("int", 1 * MiB, 256 * GiB),
    "audio": ("bool", None, None),
    "audioBitrate": ("int", 8000, 256000),
    "chunkSec": ("int", 1, 60),
    "states": ("bool", None, None),
    "stateEverySec": ("int", 5, 3600),
    "shots": ("bool", None, None),
    "shotEverySec": ("int", 5, 3600),
    "shotMaxWidth": ("int", 160, 3840),
    "shotQuality": ("float", 0.1, 0.95),
    "shotMaxBytes": ("int", 16 * KiB, 8 * MiB),
}

AUDIO_CHUNK_MAX = 4 * MiB
STOP_REASONS = ("user", "max_duration", "max_bytes", "max_total")

AUDIO_TYPES = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a"}
SHOT_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


def default_config() -> dict:
    return dict(DEFAULTS)


def _check_value(key: str, value: object) -> object:
    kind, lo, hi = BOUNDS[key]
    if kind == "bool":
        if not isinstance(value, bool):
            raise ValidationError("bad_config", f"{key} must be true or false")
        return value
    if isinstance(value, bool):
        raise ValidationError("bad_config", f"{key} must be a number")
    if kind == "int":
        if not isinstance(value, int):
            raise ValidationError("bad_config", f"{key} must be an integer {lo}..{hi}")
        if value < lo or value > hi:
            raise ValidationError("bad_config", f"{key} must be an integer {lo}..{hi}")
        return value
    if not isinstance(value, (int, float)) or value != value:  # NaN
        raise ValidationError("bad_config", f"{key} must be a number {lo}..{hi}")
    number = float(value)
    if number < lo or number > hi:
        raise ValidationError("bad_config", f"{key} must be a number {lo}..{hi}")
    return number


def validate_config(raw: dict, base: dict | None = None) -> dict:
    """Merge `raw` over `base` (defaults when None) and check every key."""
    if not isinstance(raw, dict):
        raise ValidationError("bad_config", "config must be an object")
    out = dict(base if base is not None else DEFAULTS)
    for key, value in raw.items():
        if key not in BOUNDS:
            raise ValidationError("bad_config", f"unknown config key {key!r}")
        out[key] = _check_value(key, value)
    return out


def _stored_changes(store: Store) -> dict:
    raw = store.read_recording_config()
    if raw is None or raw.get("__invalid__"):
        return {}
    try:
        validate_config(raw)
    except ValidationError:
        return {}
    return raw


def read_config(store: Store) -> dict:
    return validate_config(_stored_changes(store))


def set_config(store: Store, changes: dict, *, reset: bool = False, now: datetime) -> dict:
    del now
    if not isinstance(changes, dict):
        raise ValidationError("bad_config", "config must be an object")
    current = {} if reset else _stored_changes(store)
    merged = {**current, **changes}
    full = validate_config(merged)  # raises before anything is written
    diff = {k: full[k] for k in merged if full[k] != DEFAULTS[k]}
    store.write_recording_config(diff or None)
    return {"config": full}


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------


def _new_meta(rec_id: str, label: str, config: dict, now: datetime) -> dict:
    return {
        "id": rec_id,
        "label": label,
        "startedAt": timestr(now),
        "stoppedAt": None,
        "stopReason": None,
        "config": dict(config),
        "bytes": 0,
        "audioChunks": 0,
        "audioMime": None,
        "audioBytes": 0,
        "shots": 0,
        "shotBytes": 0,
        "states": 0,
        "stateBytes": 0,
        "lastStateAt": None,
        "lastShotAt": None,
        "lastAudioAt": None,
    }


def _check_label(label: object) -> str:
    if label is None:
        return ""
    if not isinstance(label, str) or len(label) > 80 or any(not ch.isprintable() for ch in label):
        raise ValidationError("bad_label", "label must be at most 80 printable characters")
    return label


def _all_meta(store: Store) -> list[dict]:
    out = []
    for rec_id in store.list_recording_ids():
        meta = store.read_recording_meta(rec_id)
        if meta is not None:
            out.append(meta)
    return out


def _total_bytes(metas: list[dict]) -> int:
    return sum(int(m.get("bytes") or 0) for m in metas)


def _find_active(metas: list[dict]) -> dict | None:
    live = [m for m in metas if m.get("stoppedAt") is None]
    return max(live, key=lambda m: m.get("startedAt") or "") if live else None


def _require_id(rec_id: object) -> str:
    if not isinstance(rec_id, str) or not ID_RE.match(rec_id):
        raise NotFound("unknown_recording", f"unknown recording {rec_id!r}")
    return rec_id


def _load(store: Store, rec_id: object) -> dict:
    rec_id = _require_id(rec_id)
    meta = store.read_recording_meta(rec_id)
    if meta is None:
        raise NotFound("unknown_recording", f"unknown recording {rec_id!r}")
    return meta


def start(store: Store, *, label: str = "", now: datetime) -> dict:
    label = _check_label(label)
    config = read_config(store)
    with store.locked():
        metas = _all_meta(store)
        if _find_active(metas) is not None:
            raise InvalidTransition("recording_active", "a recording is already running")
        if _total_bytes(metas) >= config["maxTotalBytes"]:
            raise ValidationError("quota_full", "recordings use all of maxTotalBytes; delete some first")
        base = "rec-" + now.strftime("%Y%m%d-%H%M%S")
        existing = set(store.list_recording_ids())
        rec_id, n = base, 1
        while rec_id in existing:
            n += 1
            rec_id = f"{base}-{n}"
        meta = _new_meta(rec_id, label, config, now)
        store.write_recording_meta(meta)
    return {"recording": meta}


def _stop_meta(store: Store, meta: dict, reason: str, now: datetime) -> dict:
    if meta.get("stoppedAt") is None:
        meta["stoppedAt"] = timestr(now)
        meta["stopReason"] = reason
        store.write_recording_meta(meta)
    return meta


def stop(store: Store, rec_id: str | None = None, *, reason: str = "user", now: datetime) -> dict:
    if reason not in STOP_REASONS:
        raise ValidationError("bad_reason", f"reason must be one of {', '.join(STOP_REASONS)}")
    with store.locked():
        if rec_id is None:
            meta = _find_active(_all_meta(store))
            if meta is None:
                raise InvalidTransition("not_recording", "no recording is running")
        else:
            meta = _load(store, rec_id)
        meta = _stop_meta(store, meta, reason, now)
    return {"recording": meta}


def active(store: Store) -> dict | None:
    return _find_active(_all_meta(store))


def get(store: Store, rec_id: str) -> dict:
    return _load(store, rec_id)


def list_recordings(store: Store) -> dict:
    metas = _all_meta(store)
    act = _find_active(metas)
    metas.sort(key=lambda m: (m.get("startedAt") or "", m.get("id") or ""), reverse=True)
    return {
        "recordings": metas,
        "totalBytes": _total_bytes(metas),
        "active": act["id"] if act else None,
        "config": read_config(store),
    }


def delete(store: Store, rec_id: str, *, now: datetime) -> dict:
    del now
    with store.locked():
        meta = _load(store, rec_id)
        if meta.get("stoppedAt") is None:
            raise InvalidTransition("recording_active", "stop the recording before deleting it")
        store.delete_recording_dir(meta["id"])
    return {"deleted": meta["id"]}


def snapshot_summary(store: Store) -> dict:
    metas = _all_meta(store)
    act = _find_active(metas)
    return {"active": act["id"] if act else None, "count": len(metas)}


# ---------------------------------------------------------------------------
# Appends
# ---------------------------------------------------------------------------


def _elapsed(meta: dict, now: datetime) -> float:
    return (now - parse_time(meta["startedAt"])).total_seconds()


def _guard(store: Store, meta: dict, size: int, now: datetime) -> str | None:
    """Return a stop reason when this append must not be written."""
    cfg = meta.get("config") or DEFAULTS
    if _elapsed(meta, now) >= cfg.get("maxDurationSec", DEFAULTS["maxDurationSec"]):
        return "max_duration"
    if int(meta.get("bytes") or 0) + size > cfg.get("maxBytes", DEFAULTS["maxBytes"]):
        return "max_bytes"
    total = _total_bytes(_all_meta(store))
    if total + size > cfg.get("maxTotalBytes", DEFAULTS["maxTotalBytes"]):
        return "max_total"
    return None


def _active_meta(store: Store, rec_id: str) -> dict:
    meta = _load(store, rec_id)
    if meta.get("stoppedAt") is not None:
        raise InvalidTransition("not_recording", f"recording {meta['id']} has stopped")
    return meta


def _base_mime(mime: object) -> str:
    if not isinstance(mime, str):
        return ""
    return mime.split(";", 1)[0].strip().lower()


def _audio_magic_ok(mime: str, data: bytes) -> bool:
    if mime == "audio/webm":
        return data[:4] == b"\x1a\x45\xdf\xa3"
    if mime == "audio/ogg":
        return data[:4] == b"OggS"
    if mime == "audio/mp4":
        return data[4:8] == b"ftyp"
    return False


def _shot_magic_ok(mime: str, data: bytes) -> bool:
    if mime == "image/jpeg":
        return data[:3] == b"\xff\xd8\xff"
    if mime == "image/png":
        return data[:8] == b"\x89PNG\r\n\x1a\n"
    if mime == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False


def append_audio(store: Store, rec_id: str, data: bytes, mime: str, *, now: datetime) -> dict:
    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise ValidationError("empty_chunk", "audio chunk is empty")
    if len(data) > AUDIO_CHUNK_MAX:
        raise ValidationError("body_too_large", f"audio chunk exceeds {AUDIO_CHUNK_MAX} bytes")
    base = _base_mime(mime)
    if base not in AUDIO_TYPES:
        raise ValidationError("bad_media", "audio must be audio/webm, audio/ogg or audio/mp4")
    with store.locked():
        meta = _active_meta(store, rec_id)
        if meta.get("audioMime") is None:
            if not _audio_magic_ok(base, bytes(data[:12])):
                raise ValidationError("bad_media", "first audio chunk does not start with its container header")
        elif meta["audioMime"] != base:
            raise ValidationError("bad_media", f"audio type changed from {meta['audioMime']} to {base}")
        reason = _guard(store, meta, len(data), now)
        if reason:
            return {"recording": _stop_meta(store, meta, reason, now), "stopped": True}
        n = int(meta.get("audioChunks") or 0) + 1
        store.write_recording_blob(meta["id"], "audio", f"{n:06d}.{AUDIO_TYPES[base]}", bytes(data))
        meta["audioMime"] = base
        meta["audioChunks"] = n
        meta["audioBytes"] = int(meta.get("audioBytes") or 0) + len(data)
        meta["bytes"] = int(meta.get("bytes") or 0) + len(data)
        meta["lastAudioAt"] = timestr(now)
        store.write_recording_meta(meta)
    return {"recording": meta, "stopped": False}


def append_shot(store: Store, rec_id: str, data: bytes, mime: str, *, now: datetime) -> dict:
    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise ValidationError("empty_chunk", "shot is empty")
    base = _base_mime(mime)
    if base not in SHOT_TYPES:
        raise ValidationError("bad_media", "shots must be image/jpeg, image/png or image/webp")
    if not _shot_magic_ok(base, bytes(data[:12])):
        raise ValidationError("bad_media", "shot bytes do not match its type")
    with store.locked():
        meta = _active_meta(store, rec_id)
        cfg = meta.get("config") or DEFAULTS
        if len(data) > cfg.get("shotMaxBytes", DEFAULTS["shotMaxBytes"]):
            raise ValidationError("body_too_large", "shot exceeds shotMaxBytes")
        last = meta.get("lastShotAt")
        every = cfg.get("shotEverySec", DEFAULTS["shotEverySec"])
        if last is not None and (now - parse_time(last)).total_seconds() < every / 2:
            raise ValidationError("too_soon", f"shots are at most one per {every / 2:g} s")
        reason = _guard(store, meta, len(data), now)
        if reason:
            return {"recording": _stop_meta(store, meta, reason, now), "stopped": True}
        n = int(meta.get("shots") or 0) + 1
        store.write_recording_blob(meta["id"], "shots", f"{n:06d}.{SHOT_TYPES[base]}", bytes(data))
        meta["shots"] = n
        meta["shotBytes"] = int(meta.get("shotBytes") or 0) + len(data)
        meta["bytes"] = int(meta.get("bytes") or 0) + len(data)
        meta["lastShotAt"] = timestr(now)
        store.write_recording_meta(meta)
    return {"recording": meta, "stopped": False}


def _state_line(snapshot: dict, now: datetime) -> bytes:
    snap = {k: v for k, v in snapshot.items() if k != "root"}
    rec = {"t": timestr(now), "hash": snapshot.get("hash", ""), "snapshot": snap}
    return (json.dumps(rec, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _append_state_locked(store: Store, meta: dict, snapshot: dict, now: datetime) -> dict:
    line = _state_line(snapshot, now)
    reason = _guard(store, meta, len(line), now)
    if reason:
        return {"recording": _stop_meta(store, meta, reason, now), "stopped": True}
    store.append_recording_line(meta["id"], line)
    meta["states"] = int(meta.get("states") or 0) + 1
    meta["stateBytes"] = int(meta.get("stateBytes") or 0) + len(line)
    meta["bytes"] = int(meta.get("bytes") or 0) + len(line)
    meta["lastStateAt"] = timestr(now)
    store.write_recording_meta(meta)
    return {"recording": meta, "stopped": False}


def append_state(store: Store, rec_id: str, snapshot: dict, *, now: datetime) -> dict:
    if not isinstance(snapshot, dict):
        raise ValidationError("bad_snapshot", "state frame must be an object")
    with store.locked():
        meta = _active_meta(store, rec_id)
        return _append_state_locked(store, meta, snapshot, now)


def tick(store: Store, *, now: datetime, snapshot_fn: Callable[[], dict]) -> dict | None:
    """Stop the active recording at maxDuration; write a state frame when due."""
    meta = active(store)
    if meta is None:
        return None
    cfg = meta.get("config") or DEFAULTS
    if _elapsed(meta, now) >= cfg.get("maxDurationSec", DEFAULTS["maxDurationSec"]):
        with store.locked():
            fresh = store.read_recording_meta(meta["id"]) or meta
            return _stop_meta(store, fresh, "max_duration", now)
    if not cfg.get("states", True):
        return meta
    last = meta.get("lastStateAt")
    every = cfg.get("stateEverySec", DEFAULTS["stateEverySec"])
    if last is not None and (now - parse_time(last)).total_seconds() < every:
        return meta
    snap = snapshot_fn()  # outside the lock: snapshot reads the store
    with store.locked():
        fresh = store.read_recording_meta(meta["id"])
        if fresh is None or fresh.get("stoppedAt") is not None:
            return fresh
        last = fresh.get("lastStateAt")
        if last is not None and (now - parse_time(last)).total_seconds() < every:
            return fresh  # another caller wrote it first
        return _append_state_locked(store, fresh, snap, now)["recording"]


# ---------------------------------------------------------------------------
# Reads for playback
# ---------------------------------------------------------------------------


def audio_stream(store: Store, rec_id: str) -> tuple[str, list[Path]]:
    meta = _load(store, rec_id)
    mime = meta.get("audioMime")
    n = int(meta.get("audioChunks") or 0)
    if not mime or n == 0:
        raise NotFound("no_audio", "this recording has no audio")
    d = store.recording_dir(meta["id"]) / "audio"
    ext = AUDIO_TYPES[mime]
    return mime, [d / f"{i:06d}.{ext}" for i in range(1, n + 1)]


def shot_path(store: Store, rec_id: str, n: int) -> tuple[str, Path]:
    meta = _load(store, rec_id)
    if isinstance(n, bool) or not isinstance(n, int) or n < 1 or n > int(meta.get("shots") or 0):
        raise NotFound("unknown_shot", f"no shot {n!r}")
    d = store.recording_dir(meta["id"]) / "shots"
    for mime, ext in SHOT_TYPES.items():
        p = d / f"{n:06d}.{ext}"
        if p.is_file() and not p.is_symlink():
            return mime, p
    raise NotFound("unknown_shot", f"no shot {n!r}")


def read_states(store: Store, rec_id: str, *, limit: int = 2000) -> list[dict]:
    meta = _load(store, rec_id)
    path = store.recording_dir(meta["id"]) / "states.jsonl"
    if not path.is_file():
        return []
    out: list[dict] = []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                out.append(obj)
    return out[-limit:] if limit > 0 else out


# ---------------------------------------------------------------------------
# Display
# ---------------------------------------------------------------------------


def _size(n: int) -> str:
    if n >= GiB:
        return f"{n / GiB:.1f} GiB"
    if n >= MiB:
        return f"{n / MiB:.1f} MiB"
    if n >= KiB:
        return f"{n / KiB:.1f} KiB"
    return f"{n} B"


def _dur(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def _limit(sec: int) -> str:
    if sec % 3600 == 0:
        return f"{sec // 3600}h"
    if sec % 60 == 0:
        return f"{sec // 60}m"
    return f"{sec}s"


def status_line(meta: dict | None, *, now: datetime) -> str:
    if not meta or meta.get("stoppedAt") is not None:
        return "not recording"
    cfg = meta.get("config") or DEFAULTS
    return (
        f"rec {meta['id']} {_dur(_elapsed(meta, now))} "
        f"{_size(int(meta.get('bytes') or 0))} of {_size(cfg.get('maxBytes', DEFAULTS['maxBytes']))}, "
        f"stops at {_limit(cfg.get('maxDurationSec', DEFAULTS['maxDurationSec']))}"
    )
