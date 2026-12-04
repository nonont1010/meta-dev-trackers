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


# -- scrape -----------------------------------------------------------------

MAX_TRANSCRIPT = 512 * 1024 * 1024
_SAMPLE_KEYS = ("input", "cacheRead", "output", "contextUsed", "contextPeak", "turns", "model", "lastAt")


def _parser_for(agent: dict, path: Path):
    harness = agent.get("harness")
    if harness == "claude":
        return parse_claude
    if harness == "antigravity" or agent.get("conversationId") is not None:
        return parse_antigravity
    # A bare `transcript` path: sniff the first objects. Claude lines carry
    # `sessionId` or a `message` object; Antigravity lines carry `step_index`.
    lines = read_lines(path)
    try:
        for n, obj in enumerate(_objects(lines)):
            if "sessionId" in obj or isinstance(obj.get("message"), dict):
                return parse_claude
            if "step_index" in obj or n >= 50:
                break
    finally:
        lines.close()
    return parse_antigravity


def scrape(store, *, agent_id: str | None = None, force: bool = False,
           homes: Homes, now: datetime) -> dict:
    """Read linked transcripts and write token samples (source: transcript).

    Never reads a transcript for an agent whose stored sample is manual,
    unless force. Writes only when the numbers changed.
    """
    from . import commands
    from .errors import NotFound
    from .model import validate_id

    plan = store.load_plan()
    if plan is None:
        raise NotFound("no_plan", "no plan.json; run init first")
    agents = [a for a in plan.get("agents", []) or [] if isinstance(a, dict) and a.get("id")]
    if agent_id is not None:
        validate_id(agent_id, field="agent")
        agents = [a for a in agents if a["id"] == agent_id]
        if not agents:
            raise NotFound("unknown_agent", f"agent {agent_id} is not in the plan")

    stored = {t.get("agent"): t for t in store.read_tokens() if isinstance(t, dict)}
    written: list[str] = []
    unchanged: list[str] = []
    skipped: list[dict] = []

    for agent in agents:
        aid = agent["id"]
        prior = stored.get(aid)
        linked = any(agent.get(k) is not None for k in ("transcript", "session", "conversationId"))
        if not linked:
            skipped.append({"id": aid, "reason": "no_link"})
            continue
        if prior is not None and prior.get("source", "manual") != "transcript" and not force:
            skipped.append({"id": aid, "reason": "manual"})
            continue
        try:
            path = resolve_transcript(store.root, agent, homes=homes)
        except PathEscape:
            skipped.append({"id": aid, "reason": "outside_jail"})
            continue
        except ValidationError:
            skipped.append({"id": aid, "reason": "bad_link"})
            continue
        if path is None:
            skipped.append({"id": aid, "reason": "not_found"})
            continue
        try:
            if path.stat().st_size > MAX_TRANSCRIPT:
                skipped.append({"id": aid, "reason": "too_large"})
                continue
            parse = _parser_for(agent, path)
            lines = read_lines(path)
            try:
                parsed = parse(lines)
            finally:
                lines.close()
        except OSError:
            skipped.append({"id": aid, "reason": "not_found"})
            continue

        sample = {"agent": aid, **{k: parsed[k] for k in _SAMPLE_KEYS if parsed[k] is not None},
                  "source": "transcript"}
        if prior is not None and prior.get("source") == "transcript" and all(
                prior.get(k) == sample.get(k) for k in _SAMPLE_KEYS):
            unchanged.append(aid)
            continue
        sample["t"] = timestr(now)
        store.write_tokens(sample)
        written.append(aid)

    snap = commands.snapshot(store, now=now)
    return {"written": written, "unchanged": unchanged, "skipped": skipped, "snapshotHash": snap["hash"]}
