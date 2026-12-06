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
from .mcp import USED_CAP, clean_name, clean_used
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


def _count_mcp(content: object, seen: dict) -> None:
    """Record `mcp__<server>__<tool>` tool_use blocks, once per block id."""
    if not isinstance(content, list):
        return
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "tool_use":
            continue
        name = block.get("name")
        if not isinstance(name, str) or not name.startswith("mcp__"):
            continue
        server = clean_name(name.split("__", 2)[1] if name.count("__") >= 1 else "")
        bid = block.get("id")
        if not server or not isinstance(bid, str) or not bid:
            continue
        seen.setdefault(bid, server)


def parse_claude(lines: Iterable[str]) -> dict:
    mcp_calls: dict[str, str] = {}
    turns: dict = {}
    model = ""
    last_at = None
    for i, e in enumerate(_objects(lines)):
        if "timestamp" in e:
            last_at = _norm_time(e["timestamp"])
        if e.get("type") != "assistant":
            continue
        msg = e.get("message")
        if isinstance(msg, dict):
            _count_mcp(msg.get("content"), mcp_calls)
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
    result = _summarize(turns, model, last_at)
    used: dict[str, int] = {}
    for server in mcp_calls.values():
        if server in used or len(used) < USED_CAP:
            used[server] = used.get(server, 0) + 1
    if used:
        result["mcp"] = used
    return result


# -- scrape -----------------------------------------------------------------

MAX_TRANSCRIPT = 512 * 1024 * 1024
_SAMPLE_KEYS = ("input", "cacheRead", "output", "contextUsed", "contextPeak", "turns", "model", "lastAt", "mcp")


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


def _linked(agent: dict) -> bool:
    return any(agent.get(k) is not None for k in ("transcript", "session", "conversationId"))


def read_counts(root: Path, agent: dict, *, homes: Homes) -> tuple[dict | None, str | None]:
    """Parse one agent's transcript into a sample (counts only, never text).
    Returns (sample, None) or (None, skip_reason). Runs where the transcript is."""
    try:
        path = resolve_transcript(root, agent, homes=homes)
    except PathEscape:
        return None, "outside_jail"
    except ValidationError:
        return None, "bad_link"
    if path is None:
        return None, "not_found"
    try:
        if path.stat().st_size > MAX_TRANSCRIPT:
            return None, "too_large"
        parse = _parser_for(agent, path)
        lines = read_lines(path)
        try:
            parsed = parse(lines)
        finally:
            lines.close()
    except OSError:
        return None, "not_found"
    return {"agent": agent["id"], **{k: parsed[k] for k in _SAMPLE_KEYS
                                     if parsed.get(k) is not None and (k != "mcp" or parsed[k])}}, None


def _plan_agents(store, agent_id: str | None) -> list[dict]:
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
    return agents


def scrape_links(store, *, agent_id: str | None = None) -> dict:
    """What a remote scraper needs: each plan agent's link and the source of
    its stored sample. Ids only; no transcript content lives on the server."""
    agents = _plan_agents(store, agent_id)
    stored = {t.get("agent"): t for t in store.read_tokens() if isinstance(t, dict)}
    rows = []
    for a in agents:
        prior = stored.get(a["id"])
        row = {k: a.get(k) for k in ("id", "harness", "session", "transcript", "conversationId")}
        row["source"] = None if prior is None else prior.get("source", "manual")
        rows.append(row)
    return {"agents": rows}


_INT_KEYS = ("input", "cacheRead", "output", "contextUsed", "contextPeak", "turns")


def clean_sample(raw: object) -> dict:
    """Validate a posted scrape sample. Unknown keys are dropped."""
    from .model import parse_time, validate_id

    if not isinstance(raw, dict):
        raise ValidationError("bad_sample", "sample must be an object")
    out = {"agent": validate_id(raw.get("agent"), field="agent")}
    for k in _INT_KEYS:
        v = raw.get(k)
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, int) or v < 0 or v > 2**53:
            raise ValidationError("bad_sample", f"{k} must be a non-negative integer")
        out[k] = v
    used = raw.get("mcp")
    if used is not None:
        try:
            out["mcp"] = clean_used(used)
        except ValueError as exc:
            raise ValidationError("bad_sample", str(exc)) from None
    m = raw.get("model")
    if m is not None:
        if not isinstance(m, str) or len(m) > 128 or not m.isprintable():
            raise ValidationError("bad_sample", "model must be at most 128 printable characters")
        out["model"] = m
    at = raw.get("lastAt")
    if at is not None:
        try:
            if not isinstance(at, str):
                raise ValueError
            parse_time(at)
        except ValueError:
            raise ValidationError("bad_sample", "lastAt must be a tracker timestamp") from None
        out["lastAt"] = at
    return out


def _apply(store, agents: list[dict], samples: dict, skipped: list, *, force: bool, now: datetime) -> dict:
    from . import commands

    stored = {t.get("agent"): t for t in store.read_tokens() if isinstance(t, dict)}
    written: list[str] = []
    unchanged: list[str] = []
    for agent in agents:
        aid = agent["id"]
        if aid not in samples:
            continue
        prior = stored.get(aid)
        if prior is not None and prior.get("source", "manual") != "transcript" and not force:
            skipped.append({"id": aid, "reason": "manual"})
            continue
        sample = {**samples[aid], "source": "transcript"}
        if prior is not None and prior.get("source") == "transcript" and all(
                prior.get(k) == sample.get(k) for k in _SAMPLE_KEYS):
            unchanged.append(aid)
            continue
        sample["t"] = timestr(now)
        store.write_tokens(sample)
        written.append(aid)
    snap = commands.snapshot(store, now=now)
    return {"written": written, "unchanged": unchanged, "skipped": skipped, "snapshotHash": snap["hash"]}


def accept_samples(store, samples: object, *, force: bool = False, now: datetime) -> dict:
    """Server side of a remote scrape: the same manual/unchanged rules as `scrape`."""
    if not isinstance(samples, list) or len(samples) > 1000:
        raise ValidationError("bad_sample", "samples must be a list of at most 1000")
    clean = [clean_sample(s) for s in samples]
    agents = _plan_agents(store, None)
    known = {a["id"] for a in agents}
    skipped = [{"id": s["agent"], "reason": "unknown_agent"} for s in clean if s["agent"] not in known]
    return _apply(store, agents, {s["agent"]: s for s in clean}, skipped, force=force, now=now)


def scrape(store, *, agent_id: str | None = None, force: bool = False,
           homes: Homes, now: datetime) -> dict:
    """Read linked transcripts and write token samples (source: transcript).

    Never reads a transcript for an agent whose stored sample is manual,
    unless force. Writes only when the numbers changed.
    """
    agents = _plan_agents(store, agent_id)
    stored = {t.get("agent"): t for t in store.read_tokens() if isinstance(t, dict)}
    samples: dict = {}
    skipped: list[dict] = []
    for agent in agents:
        aid = agent["id"]
        prior = stored.get(aid)
        if not _linked(agent):
            skipped.append({"id": aid, "reason": "no_link"})
            continue
        if prior is not None and prior.get("source", "manual") != "transcript" and not force:
            skipped.append({"id": aid, "reason": "manual"})
            continue
        sample, reason = read_counts(store.root, agent, homes=homes)
        if reason:
            skipped.append({"id": aid, "reason": reason})
        else:
            samples[aid] = sample
    return _apply(store, agents, samples, skipped, force=force, now=now)


# -- sessions ---------------------------------------------------------------

DB_TIMEOUT = 2.0
_HEAD_BYTES = 64 * 1024
_DB_SCAN_ROWS = 500
_FRACTION_RE = re.compile(r"(\.\d{6})\d+")
_AGY_SQL = """
    SELECT s.conversation_id, s.title, s.last_modified_time, s.workspace_uris, s.status,
           COALESCE(NULLIF(s.parent_conversation_id, ''), p.parent_id, '')
    FROM conversation_summaries s
    LEFT JOIN conversation_parents p ON s.conversation_id = p.conversation_id
    ORDER BY s.last_modified_time DESC
    LIMIT ?
"""


def _session_time(value: object) -> str | None:
    """SQLite datetimes carry nanoseconds; fromisoformat before 3.12 takes 6 digits."""
    if not isinstance(value, str):
        return None
    return _norm_time(_FRACTION_RE.sub(r"\1", value.strip()))


def _workspace(raw: object) -> str:
    from urllib.parse import unquote

    val = raw.strip() if isinstance(raw, str) else ""
    if val.startswith("["):
        try:
            arr = json.loads(val)
            val = next((x for x in arr if isinstance(x, str) and x.strip()), "")
        except (json.JSONDecodeError, TypeError):
            val = ""
    if val.startswith("file://"):
        val = unquote(val[len("file://"):])
    return val


def _under(workspace: str, root_real: str) -> bool:
    import os

    if not workspace:
        return False
    real = os.path.realpath(workspace)
    return real == root_real or real.startswith(root_real.rstrip("/") + "/")


def _agy_sessions(homes: Homes, errors: list) -> list[dict]:
    import sqlite3

    db = homes.agy / "conversation_summaries.db"
    if not (db.exists() or db.is_symlink()):
        return []
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=DB_TIMEOUT)
        try:
            rows = con.execute(_AGY_SQL, (_DB_SCAN_ROWS,)).fetchall()
        finally:
            con.close()
    except sqlite3.Error as exc:
        code = "db_locked" if "locked" in str(exc).lower() else "db_unreadable"
        errors.append({"harness": "antigravity", "code": code})
        return []
    out = []
    for cid, title, modified, ws, status, parent in rows:
        if not isinstance(cid, str) or not SESSION_RE.match(cid) or cid in (".", ".."):
            continue
        out.append({
            "harness": "antigravity",
            "session": cid,
            "title": title if isinstance(title, str) else "",
            "updatedAt": _session_time(modified),
            "active": status == "CASCADE_RUN_STATUS_RUNNING",
            "parent": parent if isinstance(parent, str) else "",
            "workspace": _workspace(ws),
        })
    return out


def _claude_head(path: Path) -> str:
    """cwd from the first 64 KiB. Message text is parsed but never kept."""
    try:
        with open(path, "rb") as f:
            head = f.read(_HEAD_BYTES)
    except OSError:
        return ""
    for line in head.split(b"\n")[:-1] if len(head) == _HEAD_BYTES else head.split(b"\n"):
        try:
            obj = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            continue
        if isinstance(obj, dict) and isinstance(obj.get("cwd"), str):
            return obj["cwd"]
    return ""


def _claude_sessions(homes: Homes, root_real: str, here: bool, limit: int, errors: list) -> list[dict]:
    slug = re.sub(r"[^A-Za-z0-9]", "-", root_real)
    candidates: list[tuple[float, Path]] = []
    for home in homes.claude:
        projects = home / "projects"
        if not (projects.exists() or projects.is_symlink()):
            continue
        try:
            dirs = [d for d in projects.iterdir() if d.is_dir()]
        except OSError:
            errors.append({"harness": "claude", "code": "dir_unreadable"})
            continue
        for d in dirs:
            # Claude names a project dir after its cwd with every non-alphanumeric
            # turned into '-'. With --here that prefix rules out most dirs unread.
            if here and not d.name.startswith(slug):
                continue
            try:
                files = [p for p in d.iterdir() if p.suffix == ".jsonl" and p.is_file()]
            except OSError:
                errors.append({"harness": "claude", "code": "dir_unreadable"})
                continue
            for p in files:
                if not SESSION_RE.match(p.stem):
                    continue
                try:
                    candidates.append((p.stat().st_mtime, p))
                except OSError:
                    continue
    candidates.sort(key=lambda x: x[0], reverse=True)
    out = []
    for mtime, p in candidates:
        cwd = _claude_head(p)
        if here and not _under(cwd, root_real):
            continue
        out.append({
            "harness": "claude",
            "session": p.stem,
            "title": "",
            "updatedAt": timestr(datetime.fromtimestamp(mtime, tz=timezone.utc)),
            "active": None,
            "parent": "",
            "workspace": cwd,
        })
        if len(out) >= limit:
            break
    return out


def list_sessions(*, homes: Homes, root: Path, here: bool = False, limit: int = 50) -> dict:
    """Recent Antigravity and Claude Code sessions, newest first.

    Returns ids, times, workspace paths, and Antigravity's own titles. No
    message text. A home that exists but cannot be read is listed in errors.
    """
    import os

    limit = max(1, min(int(limit), 500))
    root_real = os.path.realpath(str(root))
    errors: list[dict] = []
    rows = _agy_sessions(homes, errors)
    if here:
        rows = [r for r in rows if _under(r["workspace"], root_real)]
    rows += _claude_sessions(homes, root_real, here, limit, errors)
    rows.sort(key=lambda r: r["updatedAt"] or "", reverse=True)
    return {"sessions": rows[:limit], "errors": errors}


def link_session(store, agent_id: str, harness: str, session: str, *, now: datetime) -> dict:
    """Point a plan agent at a harness session. Drops any older transcript link."""
    from . import commands
    from .errors import NotFound
    from .model import validate_id

    validate_id(agent_id, field="agent")
    if harness not in HARNESSES:
        raise ValidationError("bad_harness", "harness must be antigravity or claude")
    session = _check_session(session)
    plan = store.load_plan()
    if plan is None:
        raise NotFound("no_plan", "no plan.json; run init first")
    for agent in plan.get("agents", []) or []:
        if isinstance(agent, dict) and agent.get("id") == agent_id:
            agent.pop("transcript", None)
            agent.pop("conversationId", None)
            agent["harness"] = harness
            agent["session"] = session
            store.save_plan(plan)
            snap = commands.snapshot(store, now=now)
            return {"agent": agent, "snapshotHash": snap["hash"]}
    raise NotFound("unknown_agent", f"agent {agent_id} is not in the plan")
