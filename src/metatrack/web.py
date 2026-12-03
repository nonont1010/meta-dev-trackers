"""HTTP adapter. Thin routing only: every mutation and every read goes
through `metatrack.commands`; every file path goes through
`metatrack.store.resolve_artifact`. This module does not validate ids,
states, or paths itself.
"""

from __future__ import annotations

import json
import mimetypes
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from metatrack import commands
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


def _post_event(store: Store, body: object, now):
    b = _as_dict(body)
    return commands.record_event(store, b.get("agent"), b.get("state"), b.get("pct"), b.get("msg"), now=now)


def _post_set(store: Store, body: object, now):
    b = _as_dict(body)
    return commands.set_task(store, b.get("id"), b.get("state"), b.get("note"), now=now)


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


_POST_ROUTES = {
    "/api/init": _post_init,
    "/api/event": _post_event,
    "/api/set": _post_set,
    "/api/check": _post_check,
    "/api/phase": _post_phase,
    "/api/tokens": _post_tokens,
    "/api/import-tasks": _post_import_tasks,
    "/api/plan": _post_plan,
    "/api/app": _post_app,
}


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

    def do_GET(self):  # noqa: N802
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
            elif path.startswith("/files/"):
                self._serve_file(store, path[len("/files/") :])
            else:
                self._send_error(404, "not_found", "no such route")
        except TrackerError as exc:
            self._send_tracker_error(exc)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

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

    def do_POST(self):  # noqa: N802
        store: Store = self.server.store  # type: ignore[attr-defined]
        path = urlsplit(self.path).path
        handler = _POST_ROUTES.get(path)
        if handler is None:
            self._send_error(404, "not_found", "no such route")
            return
        try:
            body = self._read_json_body()
            result = handler(store, body, system_now())
            self._send_json(200, {**result, "ok": True})
        except TrackerError as exc:
            self._send_tracker_error(exc)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _read_json_body(self) -> object:
        length_header = self.headers.get("Content-Length")
        try:
            length = int(length_header) if length_header is not None else 0
        except (TypeError, ValueError):
            length = 0

        if length > _MAX_BODY:
            # Do not read (and keep) an oversized body; close the
            # connection after the error response instead of draining it.
            self.close_connection = True
            raise ValidationError("body_too_large", f"body exceeds {_MAX_BODY} bytes")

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


def serve(store: Store, host: str, port: int, *, poll_interval: float = 1.0) -> int:
    """Start the threading HTTP server in a background thread. Returns the
    actual bound port (useful when `port` is 0).
    """
    httpd = _TrackerHTTPServer((host, port), _Handler, store=store, poll_interval=poll_interval)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd.server_address[1]
