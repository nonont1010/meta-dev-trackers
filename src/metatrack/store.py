"""Filesystem store: the only module that opens `.tracker/` files.

Events are append-only (`O_APPEND`). Plan, check, and token files are
written with temp-file + `os.replace` under a single `O_EXCL` lock file.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from metatrack.errors import CorruptPlan, LockTimeout, StorageError
from metatrack.model import validate_id


class Store:
    def __init__(self, root: Path, *, lock_wait: float = 15.0, lock_stale: float = 30.0):
        self._root = Path(root)
        self.lock_wait = lock_wait
        self.lock_stale = lock_stale

    @property
    def root(self) -> Path:
        return self._root

    # -- paths ---------------------------------------------------------

    def _tracker_dir(self) -> Path:
        d = self._root / ".tracker"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _plan_path(self) -> Path:
        return self._tracker_dir() / "plan.json"

    def _events_dir(self) -> Path:
        d = self._tracker_dir() / "events"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _checks_dir(self) -> Path:
        d = self._tracker_dir() / "checks"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _tokens_dir(self) -> Path:
        d = self._tracker_dir() / "tokens"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _lock_path(self) -> Path:
        return self._tracker_dir() / ".lock"

    # -- locking ---------------------------------------------------------

    @contextmanager
    def _locked(self):
        lock_path = self._lock_path()
        deadline = time.monotonic() + self.lock_wait
        while True:
            try:
                fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            except FileExistsError:
                age = None
                try:
                    age = time.time() - lock_path.stat().st_mtime
                except OSError:
                    age = None
                if age is not None and age > self.lock_stale:
                    try:
                        lock_path.unlink()
                    except OSError:
                        pass
                    continue
                if time.monotonic() >= deadline:
                    raise LockTimeout("lock_timeout", "timed out waiting for the store lock")
                time.sleep(0.02)
                continue
            else:
                break
        try:
            try:
                os.write(fd, str(os.getpid()).encode("utf-8"))
            finally:
                os.close(fd)
            yield
        finally:
            try:
                lock_path.unlink()
            except OSError:
                pass

    # -- atomic write ---------------------------------------------------

    def _atomic_write(self, target: Path, data: bytes) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=str(target.parent), prefix=target.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, str(target))
        except OSError as e:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise StorageError("io_error", str(e)) from e
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    # -- plan ------------------------------------------------------------

    def load_plan(self) -> dict | None:
        path = self._root / ".tracker" / "plan.json"
        if not path.exists():
            return None
        try:
            data = path.read_bytes()
        except OSError as e:
            raise StorageError("io_error", str(e)) from e
        try:
            obj = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise CorruptPlan("corrupt_plan", "plan.json is not valid JSON")
        if not isinstance(obj, dict):
            raise CorruptPlan("corrupt_plan", "plan.json is not a JSON object")
        return obj

    def save_plan(self, plan: dict) -> None:
        target = self._plan_path()
        data = json.dumps(plan, indent=2, sort_keys=False).encode("utf-8")
        with self._locked():
            self._atomic_write(target, data)

    # -- events ------------------------------------------------------------

    def append_event(self, event: dict) -> None:
        agent_id = validate_id(event.get("agent"), field="agent")
        events_dir = self._events_dir()
        path = events_dir / f"{agent_id}.jsonl"
        line = (json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        fd = os.open(str(path), os.O_CREAT | os.O_WRONLY | os.O_APPEND, 0o644)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)

    def read_events(self, agent_id: str) -> list[dict]:
        validate_id(agent_id, field="agent")
        path = self._root / ".tracker" / "events" / f"{agent_id}.jsonl"
        if not path.exists():
            return []
        out: list[dict] = []
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict):
                    out.append(obj)
        return out

    def list_event_ids(self) -> list[str]:
        events_dir = self._root / ".tracker" / "events"
        if not events_dir.exists():
            return []
        out = []
        for p in sorted(events_dir.iterdir()):
            if p.is_file() and p.suffix == ".jsonl":
                out.append(p.stem)
        return out

    # -- checks ------------------------------------------------------------

    def write_check(self, check: dict) -> None:
        name = validate_id(check.get("name"), field="name")
        target = self._checks_dir() / f"{name}.json"
        data = json.dumps(check, sort_keys=True, separators=(",", ":")).encode("utf-8")
        with self._locked():
            self._atomic_write(target, data)

    def read_checks(self) -> list[dict]:
        checks_dir = self._root / ".tracker" / "checks"
        if not checks_dir.exists():
            return []
        out = []
        for p in sorted(checks_dir.iterdir()):
            if not (p.is_file() and p.suffix == ".json"):
                continue
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(obj, dict):
                out.append(obj)
        return out

    # -- tokens ------------------------------------------------------------

    def write_tokens(self, sample: dict) -> None:
        agent = validate_id(sample.get("agent"), field="agent")
        target = self._tokens_dir() / f"{agent}.json"
        data = json.dumps(sample, sort_keys=True, separators=(",", ":")).encode("utf-8")
        with self._locked():
            self._atomic_write(target, data)

    # -- hosts (Wave F) -------------------------------------------------------

    def write_host(self, record: dict) -> None:
        host_id = validate_id(record.get("id"), field="host")
        target = self._tracker_dir() / "hosts" / f"{host_id}.json"
        data = json.dumps(record, sort_keys=True, separators=(",", ":")).encode("utf-8")
        with self._locked():
            self._atomic_write(target, data)

    def read_hosts(self) -> list[dict]:
        """Records whose `id` matches their file name, sorted by id."""
        hosts_dir = self._root / ".tracker" / "hosts"
        if not hosts_dir.exists():
            return []
        out = []
        for p in sorted(hosts_dir.iterdir()):
            if not (p.is_file() and p.suffix == ".json"):
                continue
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(obj, dict) and obj.get("id") == p.stem:
                out.append(obj)
        return out

    def delete_host(self, host_id: str) -> bool:
        host_id = validate_id(host_id, field="host")
        target = self._root / ".tracker" / "hosts" / f"{host_id}.json"
        with self._locked():
            try:
                target.unlink()
            except FileNotFoundError:
                return False
            except OSError as e:
                raise StorageError("io_error", str(e)) from e
        return True

    def read_presets(self) -> list[dict]:
        path = self._root / ".tracker" / "sound-presets.json"
        if not path.exists():
            return []
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            return []
        if isinstance(obj, dict) and isinstance(obj.get("presets"), list):
            return [p for p in obj["presets"] if isinstance(p, dict)]
        if isinstance(obj, list):
            return [p for p in obj if isinstance(p, dict)]
        return []

    def write_presets(self, presets: list[dict]) -> None:
        target = self._tracker_dir() / "sound-presets.json"
        data = json.dumps({"presets": presets}, indent=2).encode("utf-8")
        with self._locked():
            self._atomic_write(target, data)

    def append_feedback(self, record: dict) -> None:
        path = self._tracker_dir() / "feedback.jsonl"
        line = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        fd = os.open(str(path), os.O_CREAT | os.O_WRONLY | os.O_APPEND, 0o644)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)

    def read_feedback(self) -> list[dict]:
        path = self._root / ".tracker" / "feedback.jsonl"
        if not path.exists():
            return []
        out: list[dict] = []
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict):
                    out.append(obj)
        return out

    def read_tokens(self) -> list[dict]:
        tokens_dir = self._root / ".tracker" / "tokens"
        if not tokens_dir.exists():
            return []
        out = []
        for p in sorted(tokens_dir.iterdir()):
            if not (p.is_file() and p.suffix == ".json"):
                continue
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(obj, dict):
                out.append(obj)
        return out


def resolve_artifact(root: Path, rel: str) -> Path | None:
    """Absolute file path after realpath, or None.

    The realpath must sit inside root/out/shots, root/out/previews, or
    root/dist. Rejects absolute rel, NUL, backslashes, directories.
    A symlink whose target leaves those three directories returns None.
    """
    if not isinstance(rel, str) or rel == "":
        return None
    if "\x00" in rel or "\\" in rel:
        return None
    if rel.startswith("/"):
        return None

    root = Path(root)
    try:
        root_real = root.resolve()
    except OSError:
        return None

    candidate = root / rel
    try:
        real = candidate.resolve(strict=True)
    except OSError:
        return None

    if real.is_dir():
        return None

    allowed_dirs = [
        root_real / "out" / "shots",
        root_real / "out" / "previews",
        root_real / "dist",
    ]
    for d in allowed_dirs:
        d_real = d.resolve()
        try:
            real.relative_to(d_real)
            return real
        except ValueError:
            continue
    return None
