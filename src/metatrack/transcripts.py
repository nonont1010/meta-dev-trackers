"""Transcript lookup and token parsing (Wave E, spec/04-transcript-scraping).

Parsers return counts, a model name, and a timestamp only. No message
text, tool input, path, or title leaves this module.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator, Mapping

from .errors import PathEscape, ValidationError
from .model import timestr

MAX_LINE = 8 * 1024 * 1024
_CHUNK = 1024 * 1024
SESSION_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
HARNESSES = ("antigravity", "claude")


@dataclass(frozen=True)
class Homes:
    agy: Path
    claude: tuple[Path, ...]


def homes_from_env(environ: Mapping[str, str]) -> Homes:
    home = Path(environ.get("HOME") or Path.home())
    agy_raw = environ.get("TRACKER_AGY_HOME")
    agy = Path(agy_raw) if agy_raw else home / ".gemini" / "antigravity-cli"
    claude_raw = environ.get("TRACKER_CLAUDE_HOMES")
    if claude_raw is not None:
        claude = tuple(Path(p) for p in claude_raw.split(":") if p)
    else:
        found = [home / ".claude"]
        try:
            found += sorted(p for p in home.glob(".claude-*") if (p / "projects").is_dir())
        except OSError:
            pass
        claude = tuple(found)
    return Homes(agy=agy, claude=claude)


# -- lookup -----------------------------------------------------------------


def _inside(path: Path, jail: Path) -> bool:
    try:
        path.relative_to(jail)
    except ValueError:
        return False
    return True


def _jailed_file(candidate: Path, jail: Path) -> Path | None:
    """Realpath of candidate if it is a file inside jail's realpath.

    Missing file -> None. A file whose realpath leaves the jail -> PathEscape.
    Uses stat and realpath only; never opens the file.
    """
    try:
        jail_real = jail.resolve()
        real = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not _inside(real, jail_real):
        raise PathEscape("outside_jail", "transcript resolves outside its allowed directory")
    return real if real.is_file() else None


def _check_session(value: object) -> str:
    if not isinstance(value, str) or not SESSION_RE.match(value) or value in (".", ".."):
        raise ValidationError("bad_session", "session must match ^[A-Za-z0-9._-]{1,128}$")
    return value


def resolve_transcript(root: Path, agent: dict, *, homes: Homes) -> Path | None:
    """Path of the agent's transcript, or None when unlinked or missing.

    Raises ValidationError (bad_session, bad_harness) for a malformed link
    and PathEscape (outside_jail) when the file would leave its jail.
    """
    root = Path(root)
    rel = agent.get("transcript")
    if rel is not None:
        if (not isinstance(rel, str) or rel == "" or "\x00" in rel or "\\" in rel
                or rel.startswith("/") or ".." in rel.split("/")):
            raise PathEscape("outside_jail", "transcript must be a relative path under the project")
        return _jailed_file(root / rel, root)

    harness = agent.get("harness")
    session = agent.get("session")
    if session is None and agent.get("conversationId") is not None:
        harness, session = harness or "antigravity", agent.get("conversationId")
    if session is None:
        return None
    session = _check_session(session)
    if harness not in HARNESSES:
        raise ValidationError("bad_harness", "harness must be antigravity or claude")

    if harness == "antigravity":
        cand = homes.agy / "brain" / session / ".system_generated" / "logs" / "transcript.jsonl"
        return _jailed_file(cand, homes.agy)

    for home in homes.claude:
        projects = home / "projects"
        try:
            dirs = sorted(d for d in projects.iterdir() if d.is_dir())
        except OSError:
            continue
        for d in dirs:
            cand = d / f"{session}.jsonl"
            if cand.is_symlink() or cand.exists():
                found = _jailed_file(cand, home)
                if found is not None:
                    return found
    return None


# -- reading ----------------------------------------------------------------


def read_lines(path: Path) -> Iterator[str]:
    """Decoded lines of a file. A line longer than MAX_LINE is dropped whole
    without being held in memory; reading continues after its newline."""
    with open(path, "rb") as f:
        buf = b""
        skipping = False
        while True:
            chunk = f.readline(_CHUNK)
            if not chunk:
                break
            if skipping:
                if chunk.endswith(b"\n"):
                    skipping = False
                continue
            buf += chunk
            if len(buf) > MAX_LINE:
                buf = b""
                skipping = not chunk.endswith(b"\n")
                continue
            if buf.endswith(b"\n"):
                yield buf.decode("utf-8", errors="replace")
                buf = b""
        if buf and not skipping:
            yield buf.decode("utf-8", errors="replace")


# -- parsing ----------------------------------------------------------------


def _count(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


def _norm_time(value: object) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return timestr(dt)


def _objects(lines: Iterable[str]) -> Iterator[dict]:
    for line in lines:
        if len(line) > MAX_LINE:
            continue
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
        except (json.JSONDecodeError, RecursionError):
            continue
        if isinstance(obj, dict):
            yield obj


def _summarize(turns: dict, model: str, last_at: str | None) -> dict:
    total_in = total_cache = total_out = 0
    used = peak = 0
    for t_in, t_cache, t_out in turns.values():
        total_in += t_in
        total_cache += t_cache
        total_out += t_out
        used = t_in + t_cache
        peak = max(peak, used)
    return {
        "input": total_in,
        "cacheRead": total_cache,
        "output": total_out,
        "turns": len(turns),
        "contextUsed": used,
        "contextPeak": peak,
        "model": model,
        "lastAt": last_at,
    }


_AGY_KEYS = ("input_tokens", "cache_read_tokens", "output_tokens")


def parse_antigravity(lines: Iterable[str]) -> dict:
    turns: dict = {}
    model = ""
    last_at = None
    for i, e in enumerate(_objects(lines)):
        if isinstance(e.get("model"), str) and e["model"].strip():
            model = e["model"].strip()
        if "created_at" in e:
            last_at = _norm_time(e["created_at"])
        if not any(k in e for k in _AGY_KEYS):
            continue
        step = e.get("step_index")
        key = ("s", step) if isinstance(step, int) and not isinstance(step, bool) else ("n", i)
        turns[key] = (_count(e.get("input_tokens")), _count(e.get("cache_read_tokens")),
                      _count(e.get("output_tokens")))
    return _summarize(turns, model, last_at)


def parse_claude(lines: Iterable[str]) -> dict:
    turns: dict = {}
    model = ""
    last_at = None
    for i, e in enumerate(_objects(lines)):
        if "timestamp" in e:
            last_at = _norm_time(e["timestamp"])
        if e.get("type") != "assistant":
            continue
        msg = e.get("message")
        if not isinstance(msg, dict) or not isinstance(msg.get("usage"), dict):
            continue
        m = msg.get("model")
        if m == "<synthetic>":
            continue
        if isinstance(m, str) and m.strip():
            model = m.strip()
        u = msg["usage"]
        mid = msg.get("id")
        key = ("m", mid) if isinstance(mid, str) and mid else ("n", i)
        turns[key] = (_count(u.get("input_tokens")) + _count(u.get("cache_creation_input_tokens")),
                      _count(u.get("cache_read_input_tokens")), _count(u.get("output_tokens")))
    return _summarize(turns, model, last_at)
