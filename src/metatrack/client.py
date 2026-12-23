"""Client mode (Wave F, spec/05-build-topology, ADR-003).

`--url` or `TRACKER_URL` makes the CLI post to a tracker server instead of
writing `.tracker/`. The server is reached through an SSH reverse tunnel, so
the URL must be loopback. `--allow-insecure-url` lifts that for a trusted lab
and warns on every call. Only `urllib`; proxies and redirects are refused so
work data never leaves for another host.
"""

from __future__ import annotations

import ipaddress
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable
from urllib.parse import quote, urlsplit

from metatrack.errors import (
    InvalidTransition,
    LockTimeout,
    NotFound,
    StorageError,
    TrackerError,
    ValidationError,
)

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
TIMEOUT = 15.0
_MAX_RESPONSE = 64 * 1024 * 1024

_ERROR_BY_STATUS = {
    400: ValidationError,
    404: NotFound,
    409: InvalidTransition,
    411: ValidationError,
    413: ValidationError,
    423: LockTimeout,
    500: StorageError,
}


def check_url(url: object, *, allow_insecure: bool = False) -> tuple[str, bool]:
    """Return (base URL without trailing slash, insecure?) or raise bad_url.
    Nothing is sent before this passes."""
    if not isinstance(url, str) or not url:
        raise ValidationError("bad_url", "tracker URL is empty")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise ValidationError("bad_url", "tracker URL must be http:// or https://")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ValidationError("bad_url", "tracker URL must not carry credentials, a query, or a fragment")
    host = (parts.hostname or "").lower()
    if not host:
        raise ValidationError("bad_url", "tracker URL has no host")
    try:
        parts.port
    except ValueError:
        raise ValidationError("bad_url", "tracker URL has a bad port") from None
    loopback = host in LOOPBACK_HOSTS
    if not loopback:
        try:
            loopback = ipaddress.ip_address(host) in (ipaddress.ip_address("127.0.0.1"), ipaddress.ip_address("::1"))
        except ValueError:
            loopback = False
    if not loopback and not allow_insecure:
        raise ValidationError(
            "bad_url",
            f"refusing non-loopback tracker URL host {host!r}: use an SSH tunnel to 127.0.0.1, "
            "or --allow-insecure-url on a trusted network",
        )
    if parts.path not in ("", "/"):
        raise ValidationError("bad_url", "tracker URL must not have a path")
    return f"{parts.scheme}://{parts.netloc}", not loopback


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        raise ValidationError("bad_url", "the tracker server answered with a redirect; refusing to follow it")


def _opener() -> urllib.request.OpenerDirector:
    # No ProxyHandler entries: HTTP(S)_PROXY must not route loopback traffic away.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


class Client:
    """Posts the JSON the server already accepts, with host labels in headers."""

    def __init__(
        self,
        url: str,
        *,
        host_id: str | None,
        allow_insecure: bool = False,
        warn: Callable[[str], None] | None = None,
        opener: urllib.request.OpenerDirector | None = None,
    ) -> None:
        self.base, self.insecure = check_url(url, allow_insecure=allow_insecure)
        self.host_id = host_id
        self._warn = warn or (lambda msg: print(msg, file=sys.stderr, flush=True))
        self._opener = opener or _opener()

    def _headers(self) -> dict:
        h = {"Accept": "application/json", "X-Tracker-Remote": "1"}
        if self.host_id:
            h["X-Tracker-Host"] = self.host_id
        return h

    def _send(self, method: str, path: str, body: object | None) -> dict:
        if self.insecure:
            self._warn(f"meta-track: warning: sending to {self.base} without SSH; "
                       "anyone on the network can read and forge this traffic")
        data = None
        headers = self._headers()
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with self._opener.open(req, timeout=TIMEOUT) as resp:
                raw = resp.read(_MAX_RESPONSE + 1)
                status = resp.status
        except urllib.error.HTTPError as e:
            raw, status = e.read(_MAX_RESPONSE + 1), e.code
        except TrackerError:
            raise
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise StorageError("server_unreachable", f"cannot reach {self.base}: {reason}") from None
        if len(raw) > _MAX_RESPONSE:
            raise StorageError("bad_response", "tracker response is too large")
        try:
            obj = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise StorageError("bad_response", f"tracker answered {status} with a non-JSON body") from None
        if status >= 400 or (isinstance(obj, dict) and obj.get("ok") is False):
            err = obj.get("error") if isinstance(obj, dict) else None
            code = err.get("code") if isinstance(err, dict) else "http_error"
            message = err.get("message") if isinstance(err, dict) else f"HTTP {status}"
            cls = _ERROR_BY_STATUS.get(status, StorageError)
            raise cls(str(code), str(message))
        if not isinstance(obj, dict):
            raise StorageError("bad_response", "tracker answered with a non-object")
        obj.pop("ok", None)
        return obj

    def get(self, path: str) -> dict:
        return self._send("GET", path, None)

    def post(self, path: str, body: object) -> dict:
        return self._send("POST", path, body)

    def download(self, path: str, dest: Path, *, force: bool = False, timeout: float = 310.0) -> dict:
        dest = Path(dest)
        if dest.exists() and dest.is_dir():
            raise ValidationError("bad_path", f"output path is a directory: {dest}")
        if dest.parent.exists() and not dest.parent.is_dir():
            raise ValidationError("bad_path", f"output parent is not a directory: {dest.parent}")
        if dest.exists() and not force:
            raise ValidationError("file_exists", f"output file already exists: {dest}")
        if self.insecure:
            self._warn(f"meta-track: warning: sending to {self.base} without SSH; "
                       "anyone on the network can read and forge this traffic")
        headers = self._headers()
        headers["Accept"] = "video/mp4, application/json"
        req = urllib.request.Request(self.base + path, method="GET", headers=headers)
        try:
            with self._opener.open(req, timeout=timeout) as resp:
                dest.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=".metatrack-dl-", suffix=".tmp")
                tmp_path = Path(tmp_name)
                total = 0
                try:
                    with os.fdopen(fd, "wb") as dst:
                        while True:
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            dst.write(chunk)
                            total += len(chunk)
                    os.replace(tmp_path, dest)
                except Exception:
                    try:
                        tmp_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    raise
                return {"bytes": total, "headers": {k.lower(): v for k, v in resp.headers.items()}}
        except urllib.error.HTTPError as e:
            raw, status = e.read(_MAX_RESPONSE + 1), e.code
            try:
                obj = json.loads(raw.decode("utf-8")) if raw else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                obj = {}
            err = obj.get("error") if isinstance(obj, dict) else None
            code = err.get("code") if isinstance(err, dict) else "http_error"
            message = err.get("message") if isinstance(err, dict) else f"HTTP {status}"
            cls = _ERROR_BY_STATUS.get(status, StorageError)
            raise cls(str(code), str(message)) from None
        except TrackerError:
            raise
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise StorageError("server_unreachable", f"cannot reach {self.base}: {reason}") from None


def seg(value: str) -> str:
    """One URL path segment; the server validates the id itself."""
    return quote(str(value), safe="")
