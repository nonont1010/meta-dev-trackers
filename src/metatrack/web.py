"""HTTP adapter. Thin routing only: every mutation and every read goes
through `metatrack.commands`; every file path goes through
`metatrack.store.resolve_artifact`. This module does not validate ids,
states, or paths itself.
"""

from __future__ import annotations

import json
import mimetypes
import re
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from metatrack import commands, feedback as feedback_log, recording
from metatrack.clock import system_now
from metatrack.errors import (
    CorruptPlan,
    InvalidTransition,
    LockTimeout,
    NotFound,
    PathEscape,
    StorageError,
    TrackerError,
    ValidationError,
)
from metatrack.store import Store, resolve_artifact

INDEX_PATH = Path(__file__).resolve().parent / "resources" / "index.html"

_MAX_BODY = 65536
# A host record may carry 1024 MCP server records (Wave H): about 200 KiB.
_BODY_LIMITS = {"/api/host": 512 * 1024}
_LOOPBACK_NAMES = ("127.0.0.1", "localhost", "::1")
_PING_SECONDS = 15.0

_STATUS_BY_TYPE = {
    ValidationError: 400,
    NotFound: 404,
    PathEscape: 404,
    InvalidTransition: 409,
    LockTimeout: 423,
    CorruptPlan: 500,
    StorageError: 500,
}


def _status_for(exc: TrackerError) -> int:
    if exc.code == "bad_origin":
        return 403
    return _STATUS_BY_TYPE.get(type(exc), 500)


# ---------------------------------------------------------------------------
# POST body -> command dispatch. Each handler only extracts fields from the
# parsed JSON body and forwards them positionally; metatrack.commands does
# every validation.
# ---------------------------------------------------------------------------


def _as_dict(body: object) -> dict:
    return body if isinstance(body, dict) else {}


def _post_init(store: Store, body: object, now):
    b = _as_dict(body)
    return commands.init_project(store, b.get("name"), force=bool(b.get("force", False)), now=now)


def _header_host(headers) -> str | None:
    value = headers.get("X-Tracker-Host") if headers is not None else None
    return value or None


def _is_remote(headers) -> bool:
    return headers is not None and headers.get("X-Tracker-Remote") == "1"


def _post_event(store: Store, body: object, now, headers=None):
    b = _as_dict(body)
    host = b.get("host") if "host" in b else _header_host(headers)
    return commands.record_event(store, b.get("agent"), b.get("state"), b.get("pct"), b.get("msg"), now=now,
                                 host=host, harness=b.get("harness"))


def _post_set(store: Store, body: object, now, headers=None):
    b = _as_dict(body)
    host = b.get("host") if "host" in b else _header_host(headers)
    return commands.set_task(store, b.get("id"), b.get("state"), b.get("note"), now=now, host=host,
                             harness=b.get("harness"), force=bool(b.get("force")))


def _post_host(store: Store, body: object, now, headers=None):
    """Register a host. `remote` and `via` come from the X-Tracker-Remote
    header (a label, not authentication: ADR-003), never from the body."""
    host = _as_dict(body).get("host")
    if not isinstance(host, dict):
        raise ValidationError("bad_host", "body must be {host: {...}}")
    remote = _is_remote(headers)
    return commands.register_host(store, host, remote=remote, via="ssh-tunnel" if remote else "local", now=now)


def _post_scrape_samples(store: Store, body: object, now):
    b = _as_dict(body)
    force = b.get("force", False)
    if not isinstance(force, bool):
        raise ValidationError("bad_number", "force must be true or false")
    return commands.accept_scrape_samples(store, b.get("samples"), force=force, now=now)


def _post_check(store: Store, body: object, now):
    b = _as_dict(body)
    return commands.record_check(store, b.get("name"), b.get("status"), b.get("detail"), now=now)


def _post_phase(store: Store, body: object, now):
    b = _as_dict(body)
    return commands.set_phase(store, b.get("id"), b.get("status"), now=now)


def _post_tokens(store: Store, body: object, now):
    b = _as_dict(body)
    return commands.record_tokens(
        store,
        b.get("agent"),
        b.get("input"),
        b.get("cacheRead"),
        b.get("output"),
        b.get("contextUsed"),
        b.get("model"),
        now=now,
    )


def _post_scrape(store: Store, body: object, now):
    b = _as_dict(body)
    agent_id = b.get("id")
    force = b.get("force", False)
    if not isinstance(force, bool):
        raise ValidationError("bad_number", "force must be true or false")
    return commands.scrape(store, agent_id=agent_id, force=force, now=now)


def _post_link(store: Store, body: object, now):
    b = _as_dict(body)
    return commands.link_session(store, b.get("id"), b.get("harness"), b.get("session"), now=now)


# Only the feedback routes accept a cross-origin page (the previewOrigins
# allowlist). Every other POST writes tracker state, so a request carrying an
# Origin other than this server's own is refused. A request with no Origin
# (curl, scripts, the CLI over HTTP) is allowed.
def _post_rec_config(store: Store, body: object, now):
    b = dict(_as_dict(body))
    reset = bool(b.pop("reset", False))
    return commands.set_recording_config(store, b, reset=reset, now=now)


def _post_rec_start(store: Store, body: object, now):
    label = _as_dict(body).get("label", "")
    return commands.record_start(store, label=label, now=now)


def _post_rec_stop(store: Store, body: object, now):
    return commands.record_stop(store, _as_dict(body).get("id"), now=now)


def _post_rec_delete(store: Store, body: object, now):
    return commands.record_delete(store, _as_dict(body).get("id"), now=now)


_CORS_ROUTES = frozenset({"/api/feedback", "/api/feedback/ack"})


def _post_import_tasks(store: Store, body: object, now):
    return commands.import_tasks(store, body, now=now)


def _post_plan(store: Store, body: object, now):
    b = _as_dict(body)
    kwargs = {}
    out = b.get("out")
    if out:
        kwargs["out_dir"] = out
    return commands.apply_manifest(
        store, b.get("manifest", ""), phase_overrides=b.get("phase") or {}, now=now, **kwargs
    )


def _post_app(store: Store, body: object, now):
    b = _as_dict(body)
    return commands.set_app(store, b.get("url"), b.get("label"), now=now)


def _post_presets(store: Store, body: object, now):
    b = _as_dict(body)
    if "presets" in b:
        raise ValidationError("bad_preset", "preset list replace is not supported")
    if "delete" in b:
        return commands.delete_preset(store, b.get("delete"), now=now)
    preset = b.get("preset")
    if not isinstance(preset, dict):
        raise ValidationError("bad_preset", "preset object required")
    return commands.save_preset(store, preset, now=now)


def _post_feedback(store: Store, body: object, now):
    b = _as_dict(body)
    return commands.add_feedback(
        store,
        b.get("text"),
        target=b.get("target") or "",
        surface="web",
        viewport=b.get("viewport") or "",
        now=now,
    )


def _post_feedback_ack(store: Store, body: object, now):
    b = _as_dict(body)
    return commands.ack_feedback(store, b.get("id"), now=now)


# Routes whose handler also reads the X-Tracker-Host / X-Tracker-Remote labels.
_HEADER_ROUTES = frozenset({"/api/event", "/api/set", "/api/host"})

_POST_ROUTES = {
    "/api/init": _post_init,
    "/api/event": _post_event,
    "/api/set": _post_set,
    "/api/check": _post_check,
    "/api/phase": _post_phase,
    "/api/tokens": _post_tokens,
    "/api/scrape": _post_scrape,
    "/api/scrape/samples": _post_scrape_samples,
    "/api/host": _post_host,
    "/api/link": _post_link,
    "/api/import-tasks": _post_import_tasks,
    "/api/plan": _post_plan,
    "/api/app": _post_app,
    "/api/sound-presets": _post_presets,
    "/api/recordings/config": _post_rec_config,
    "/api/recordings/start": _post_rec_start,
    "/api/recordings/stop": _post_rec_stop,
    "/api/recordings/delete": _post_rec_delete,
    "/api/feedback": _post_feedback,
    "/api/feedback/ack": _post_feedback_ack,
}


class _Responded(Exception):
    """A raw route already sent its own error response."""


_REC_RAW_RE = re.compile(r"^/api/recordings/([^/]+)/(audio|shot)$")
_REC_GET_RE = re.compile(r"^/api/recordings/([^/]+)(?:/(audio|states|mp4|shots/([0-9]+)))?$")


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "metatrack/1"

    # Keep test output quiet; access logging is not part of this contract.
    def log_message(self, fmt, *args):  # noqa: D401, ANN001
        pass

    # -- small response helpers -----------------------------------------

    def _send_json(self, status: int, obj: object) -> None:
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        origin = getattr(self, "_cors_origin", None)
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, status: int, text: str, content_type: str = "text/plain; charset=utf-8") -> None:
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, status: int, code: str, message: str) -> None:
        self._send_json(status, {"ok": False, "error": {"code": code, "message": message}})

    def _send_tracker_error(self, exc: TrackerError) -> None:
        self._send_error(_status_for(exc), exc.code, exc.message)

    # -- GET ---------------------------------------------------------------

    def _host_ok(self) -> bool:
        """DNS-rebinding guard: the Host header must name this server.

        A page on attacker.example whose DNS later points at 127.0.0.1 sends
        `Host: attacker.example`; same-origin rules would then let it read the
        board. Only loopback names and the address `serve` was bound to pass.
        """
        raw = (self.headers.get("Host") or "").strip().lower()
        if not raw:
            return False
        if raw.startswith("["):
            name = raw[1 : raw.find("]")] if "]" in raw else ""
        else:
            name = raw.rsplit(":", 1)[0] if raw.count(":") == 1 else raw
        allowed = set(_LOOPBACK_NAMES)
        bound = str(self.server.server_address[0]).lower()  # type: ignore[attr-defined]
        if bound not in ("", "0.0.0.0", "::"):
            allowed.add(bound)
        allowed.update(getattr(self.server, "extra_hosts", ()))
        return name in allowed

    def _refuse_host(self) -> bool:
        if self._host_ok():
            return False
        self.close_connection = True
        self._send_error(403, "bad_host_header", "Host header does not name this tracker")
        return True

    def do_GET(self):  # noqa: N802
        if self._refuse_host():
            return
        store: Store = self.server.store  # type: ignore[attr-defined]
        path = urlsplit(self.path).path

        try:
            if path == "/":
                self._serve_index()
            elif path == "/healthz":
                self._send_text(200, "ok")
            elif path == "/api/state":
                snap = commands.snapshot(store, now=system_now())
                self._send_json(200, snap)
            elif path == "/api/stream":
                self._serve_stream(store)
            elif path.startswith("/api/agent/"):
                agent_id = unquote(path[len("/api/agent/") :])
                result = commands.agent_events(store, agent_id)
                self._send_json(200, result)
            elif path == "/api/mcp":
                self._send_json(200, commands.discover_mcp(store.root))
            elif path == "/api/docs":
                self._send_json(200, commands.list_docs(store))
            elif path.startswith("/api/docs/"):
                rel = unquote(path[len("/api/docs/") :])
                self._send_json(200, commands.read_doc(store, rel))
            elif path == "/api/sound-presets":
                self._send_json(200, commands.list_presets(store))
            elif path == "/api/feedback":
                self._send_json(200, commands.list_feedback(store))
            elif path == "/api/scrape/links":
                query = parse_qs(urlsplit(self.path).query)
                agent = query.get("id", [None])[-1]
                self._send_json(200, commands.scrape_links(store, agent_id=agent))
            elif path == "/api/sessions":
                query = parse_qs(urlsplit(self.path).query)
                here = query.get("here", ["0"])[-1] in ("1", "true")
                self._send_json(200, commands.list_sessions(store, here=here))
            elif path == "/api/recordings":
                self._send_json(200, commands.list_recordings(store))
            elif path == "/api/recordings/config":
                self._send_json(200, {"config": commands.recording_config(store)})
            elif path.startswith("/api/recordings/"):
                self._get_recording(store, path)
            elif path == "/studio.js":
                self._serve_resource("studio.js", "text/javascript; charset=utf-8")
            elif path == "/sidekick.js":
                self._serve_resource("sidekick.js", "text/javascript; charset=utf-8")
            elif path.startswith("/files/"):
                self._serve_file(store, path[len("/files/") :])
            else:
                self._send_error(404, "not_found", "no such route")
        except TrackerError as exc:
            self._send_tracker_error(exc)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _get_recording(self, store: Store, path: str) -> None:
        m = _REC_GET_RE.match(path)
        if m is None:
            self._send_error(404, "not_found", "no such route")
            return
        rec_id, what, shot_n = unquote(m.group(1)), m.group(2), m.group(3)
        if what is None:
            self._send_json(200, {"recording": commands.get_recording(store, rec_id)})
        elif what == "states":
            self._send_json(200, {"states": recording.read_states(store, rec_id)})
        elif what == "audio":
            mime, chunks = recording.audio_stream(store, rec_id)
            self._send_files(mime, chunks)
        elif what == "mp4":
            query = parse_qs(urlsplit(self.path).query)
            source = query.get("source", ["auto"])[-1]
            with tempfile.TemporaryDirectory(prefix="metatrack-http-mp4-") as tmp_str:
                out_path = Path(tmp_str) / "export.mp4"
                info = commands.record_export(store, rec_id, out_path, source=source, force=True)
                self._send_files(
                    "video/mp4",
                    [out_path],
                    extra_headers={
                        "Content-Disposition": f'attachment; filename="{info["id"]}.mp4"',
                        "X-Metatrack-Source": str(info["source"]),
                        "X-Metatrack-Frames": str(info["frames"]),
                        "X-Metatrack-Audio": "1" if info["hasAudio"] else "0",
                    },
                )
        else:
            mime, p = recording.shot_path(store, rec_id, int(shot_n))
            self._send_files(mime, [p])

    def _send_files(self, mime: str, paths: list, *, extra_headers: dict[str, str] | None = None) -> None:
        sizes = []
        try:
            for p in paths:
                sizes.append(p.stat().st_size)
        except OSError:
            raise NotFound("unknown_recording", "recording file is missing")
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(sum(sizes)))
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        for p, size in zip(paths, sizes):
            left = size
            with open(p, "rb") as f:
                while left > 0:
                    buf = f.read(min(65536, left))
                    if not buf:
                        self.close_connection = True
                        return
                    self.wfile.write(buf)
                    left -= len(buf)

    def _serve_resource(self, name: str, content_type: str) -> None:
        path = Path(__file__).resolve().parent / "resources" / name
        try:
            data = path.read_bytes()
        except OSError:
            self._send_error(404, "not_found", "no such file")
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _serve_index(self) -> None:
        data = INDEX_PATH.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _serve_file(self, store: Store, rel_encoded: str) -> None:
        rel = unquote(rel_encoded)
        resolved = resolve_artifact(store.root, rel)
        if resolved is None:
            self._send_error(404, "not_found", "no such file")
            return
        try:
            data = resolved.read_bytes()
        except OSError:
            self._send_error(404, "not_found", "no such file")
            return
        content_type = mimetypes.guess_type(str(resolved))[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _serve_stream(self, store: Store) -> None:
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

        poll_interval = self.server.poll_interval  # type: ignore[attr-defined]
        try:
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

        last_hash = None
        last_sent = time.monotonic()
        while True:
            try:
                snap = commands.snapshot(store, now=system_now())
            except TrackerError:
                return

            now_mono = time.monotonic()
            try:
                if snap.get("hash") != last_hash:
                    payload = json.dumps(snap)
                    self.wfile.write(f"event: state\ndata: {payload}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    last_hash = snap.get("hash")
                    last_sent = now_mono
                elif now_mono - last_sent >= _PING_SECONDS:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_sent = now_mono
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

            time.sleep(poll_interval)

    # -- POST ----------------------------------------------------------

    def _allow_origin(self, store: Store) -> str | None:
        origin = self.headers.get("Origin")
        if origin is None or origin == "":
            return None
        host = self.headers.get("Host") or ""
        if origin in (f"http://{host}", f"https://{host}"):
            return origin
        plan = store.load_plan()
        if origin in feedback_log.allowed_origins(plan):
            return origin
        raise ValidationError("bad_origin", "origin is not allowed")

    def do_OPTIONS(self):  # noqa: N802
        if self._refuse_host():
            return
        store: Store = self.server.store  # type: ignore[attr-defined]
        path = urlsplit(self.path).path
        if path not in _CORS_ROUTES:
            self._send_error(404, "not_found", "no such route")
            return
        try:
            origin = self._allow_origin(store)
        except TrackerError as exc:
            self._send_tracker_error(exc)
            return
        self.send_response(204)
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):  # noqa: N802
        if self._refuse_host():
            return
        store: Store = self.server.store  # type: ignore[attr-defined]
        path = urlsplit(self.path).path
        handler = _POST_ROUTES.get(path)
        raw = _REC_RAW_RE.match(path) if handler is None else None
        if handler is None and raw is None:
            self._send_error(404, "not_found", "no such route")
            return
        self._cors_origin = None
        if path not in _CORS_ROUTES:
            origin = self.headers.get("Origin")
            host = self.headers.get("Host") or ""
            if origin and origin not in (f"http://{host}", f"https://{host}"):
                self.close_connection = True
                self._send_tracker_error(ValidationError("bad_origin", "origin is not allowed"))
                return
        else:
            try:
                self._cors_origin = self._allow_origin(store)
            except TrackerError as exc:
                self._send_tracker_error(exc)
                return
        try:
            if raw is not None:
                result = self._post_raw(store, unquote(raw.group(1)), raw.group(2))
            else:
                body = self._read_json_body(_BODY_LIMITS.get(path, _MAX_BODY))
                if path in _HEADER_ROUTES:
                    result = handler(store, body, system_now(), self.headers)
                else:
                    result = handler(store, body, system_now())
            self._send_json(200, {**result, "ok": True})
        except _Responded:
            pass
        except TrackerError as exc:
            self._send_tracker_error(exc)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _post_raw(self, store: Store, rec_id: str, kind: str) -> dict:
        length_header = self.headers.get("Content-Length")
        try:
            length = int(length_header) if length_header is not None else -1
        except (TypeError, ValueError):
            length = -1
        if length < 0:
            self.close_connection = True
            self._send_error(411, "length_required", "a valid Content-Length is required")
            raise _Responded()
        if kind == "audio":
            limit = recording.AUDIO_CHUNK_MAX
        else:
            meta = recording.active(store)
            cfg = meta["config"] if meta and isinstance(meta.get("config"), dict) else commands.recording_config(store)
            limit = int(cfg.get("shotMaxBytes", recording.DEFAULTS["shotMaxBytes"]))
        if length > limit:
            self.close_connection = True
            self._send_error(413, "body_too_large", f"body exceeds {limit} bytes")
            raise _Responded()
        data = self.rfile.read(length) if length > 0 else b""
        mime = self.headers.get("Content-Type") or ""
        fn = commands.append_audio if kind == "audio" else commands.append_shot
        return fn(store, rec_id, data, mime, now=system_now())

    def _read_json_body(self, limit: int = _MAX_BODY) -> object:
        length_header = self.headers.get("Content-Length")
        try:
            length = int(length_header) if length_header is not None else 0
        except (TypeError, ValueError):
            length = 0

        if length > limit:
            # Do not read (and keep) an oversized body; close the
            # connection after the error response instead of draining it.
            self.close_connection = True
            raise ValidationError("body_too_large", f"body exceeds {limit} bytes")

        raw = self.rfile.read(length) if length > 0 else b""
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValidationError("bad_manifest", "request body is not valid JSON")


class _TrackerHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, handler_cls, *, store: Store, poll_interval: float):
        super().__init__(server_address, handler_cls)
        self.store = store
        self.poll_interval = poll_interval


SCRAPE_EVERY_MIN = 5


def scrape_loop(store: Store, every: float, stop: threading.Event, *, now=system_now, log=None) -> None:
    """Scrape all linked agents every `every` seconds until `stop` is set.
    A TrackerError is logged once per distinct code and the loop goes on."""
    last_code = None
    while not stop.wait(every):
        try:
            commands.scrape(store, now=now())
            last_code = None
        except TrackerError as exc:
            if exc.code != last_code and log is not None:
                log(f"scrape: {exc.code}")
            last_code = exc.code


def start_scraper(store: Store, every: float) -> threading.Event:
    """Run scrape_loop in a daemon thread. Set the returned event to stop it."""
    import sys

    stop = threading.Event()
    threading.Thread(
        target=scrape_loop, args=(store, every, stop),
        kwargs={"log": lambda msg: print(msg, file=sys.stderr, flush=True)}, daemon=True,
    ).start()
    return stop


RECORD_TICK_SEC = 1.0
RECORD_IDLE_SEC = 5.0


def recorder_loop(store: Store, stop: threading.Event, *, now=system_now, log=None) -> None:
    """Call record_tick every RECORD_TICK_SEC while a recording is active,
    else check every 5 s. A TrackerError is logged once per distinct code."""
    last_code = None
    wait = RECORD_IDLE_SEC
    while not stop.wait(wait):
        try:
            commands.record_tick(store, now=now())
            last_code = None
            wait = RECORD_TICK_SEC if recording.active(store) else RECORD_IDLE_SEC
        except TrackerError as exc:
            if exc.code != last_code and log is not None:
                log(f"record: {exc.code}")
            last_code = exc.code
            wait = RECORD_IDLE_SEC


def start_recorder(store: Store) -> threading.Event:
    """Run recorder_loop in a daemon thread. Set the returned event to stop it."""
    import sys

    stop = threading.Event()
    threading.Thread(
        target=recorder_loop, args=(store, stop),
        kwargs={"log": lambda msg: print(msg, file=sys.stderr, flush=True)}, daemon=True,
    ).start()
    return stop


def serve(store: Store, host: str, port: int, *, poll_interval: float = 1.0,
          allow_hosts: tuple[str, ...] = ()) -> int:
    """Start the threading HTTP server in a background thread. Returns the
    actual bound port (useful when `port` is 0). `allow_hosts` adds Host
    header names beyond loopback and the bound address (DNS-rebinding guard).
    """
    httpd = _TrackerHTTPServer((host, port), _Handler, store=store, poll_interval=poll_interval)
    httpd.extra_hosts = tuple(h.strip().lower().strip("[]") for h in allow_hosts if h.strip())
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd.server_address[1]
