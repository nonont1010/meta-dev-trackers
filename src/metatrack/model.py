"""Pure functions: no I/O, no wall clock. `now` is always passed in.

Covers time formatting, id validation, derived state, snapshot reduction,
token pricing, manifest compilation, and small security-sensitive helpers
(`safe_href`, `canonical_hash`).
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

from metatrack.errors import ValidationError
from metatrack.mcp import MCP_HARNESSES

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

EVENT_STATES = {"start", "progress", "done", "blocked", "failed", "note", "reset"}
CHECK_STATUSES = {"pass", "fail", "running", "skip"}
PHASE_STATUSES = {"pending", "active", "done"}
DERIVED_STATES = {"queued", "running", "done", "blocked", "failed"}

BUILD_STATE_MAP = {
    "queued": "pending",
    "running": "running",
    "done": "done",
    "blocked": "blocked",
    "failed": "failed",
}

_TIME_FMT = "%Y-%m-%dT%H:%M:%S"

# ---------------------------------------------------------------------------
# Time
# ---------------------------------------------------------------------------


def timestr(dt: datetime) -> str:
    """YYYY-MM-DDTHH:MM:SS.mmmZ, UTC."""
    dt = dt.astimezone(timezone.utc)
    ms = dt.microsecond // 1000
    return f"{dt.strftime(_TIME_FMT)}.{ms:03d}Z"


def parse_time(s: str) -> datetime:
    """Parses timestr() output back into a tz-aware UTC datetime."""
    raw = s[:-1] if s.endswith("Z") else s
    dt = datetime.strptime(raw, "%Y-%m-%dT%H:%M:%S.%f")
    return dt.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Identifiers
# ---------------------------------------------------------------------------


def validate_id(value: object, *, field: str) -> str:
    if not isinstance(value, str) or not ID_RE.match(value):
        raise ValidationError("bad_id", f"{field}: invalid id {value!r}")
    return value


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------


TARGET_RE = re.compile(r"^[a-z0-9]{1,16}-[a-z0-9_]{1,16}$")


def validate_target(value: object) -> str:
    """A platform tuple such as `linux-aarch64`."""
    if not isinstance(value, str) or not TARGET_RE.match(value):
        raise ValidationError("bad_target", f"bad target {value!r}; expected like linux-aarch64")
    return value


def event_host(events: list[dict]) -> str | None:
    """The host of the last kept event that names a valid one."""
    for ev in reversed(events):
        if isinstance(ev, dict) and ev.get("state") in EVENT_STATES:
            h = ev.get("host")
            if isinstance(h, str) and ID_RE.match(h):
                return h
    return None


def event_harness(events: list[dict]) -> str | None:
    """The harness of the last kept event that names a known one."""
    for ev in reversed(events):
        if isinstance(ev, dict) and ev.get("state") in EVENT_STATES:
            h = ev.get("harness")
            if h in MCP_HARNESSES:
                return h
    return None


def agent_mcp(harness: str | None, host_record: dict | None, sample: dict | None) -> dict | None:
    """`{configured, used}` for one agent, or None when both are empty."""
    configured: set[str] = set()
    if harness and isinstance(host_record, dict):
        for s in host_record.get("mcp") or []:
            if isinstance(s, dict) and s.get("harness") == harness and s.get("enabled", True) \
                    and isinstance(s.get("name"), str):
                configured.add(s["name"])
    used = sample.get("mcp") if isinstance(sample, dict) else None
    used = dict(used) if isinstance(used, dict) else {}
    if not configured and not used:
        return None
    return {"configured": sorted(configured), "used": used}


def new_plan(project: str, now: datetime) -> dict:
    if not isinstance(project, str) or project.strip() == "":
        raise ValidationError("empty_name", "project name is required")
    return {
        "project": project,
        "tagline": "",
        "startedAt": timestr(now),
        "appUrl": "",
        "appLabel": "",
        "targets": [["core", "Core"]],
        "phases": [],
        "agents": [],
    }


# ---------------------------------------------------------------------------
# Derived agent state (swarm rules)
# ---------------------------------------------------------------------------


def derive_agent(events: list[dict]) -> dict:
    state = "queued"
    pct = None
    last_msg = None
    last_t = None
    started_at = None
    ended_at = None
    saw_note = False

    for ev in events:
        if not isinstance(ev, dict):
            continue
        st = ev.get("state")
        if st not in EVENT_STATES:
            continue

        last_msg = ev.get("msg")
        last_t = ev.get("t")

        if st == "note":
            saw_note = True
            continue
        if st == "reset":
            state = "queued"
            pct = None
            started_at = None
            ended_at = None
            saw_note = False
            continue
        if st == "start":
            state = "running"
            p = ev.get("pct")
            pct = 0 if p is None else p
            if started_at is None:
                started_at = ev.get("t")
        elif st == "progress":
            state = "running"
            p = ev.get("pct")
            if p is not None:
                pct = p
        elif st == "done":
            state = "done"
            pct = 100
            ended_at = ev.get("t")
        elif st == "blocked":
            state = "blocked"
            p = ev.get("pct")
            if p is not None:
                pct = p
            ended_at = ev.get("t")
        elif st == "failed":
            state = "failed"
            p = ev.get("pct")
            if p is not None:
                pct = p
            ended_at = ev.get("t")

    if state == "queued" and saw_note:
        state = "running"

    return {
        "state": state,
        "pct": pct,
        "lastMsg": last_msg,
        "lastT": last_t,
        "startedAt": started_at,
        "endedAt": ended_at,
        "eventCount": len(events),
    }


# ---------------------------------------------------------------------------
# Pricing / tokens
# ---------------------------------------------------------------------------

# Claude rows: USD per 1M tokens (in / cache-read / out), pricing spec 2026-11-03.
_CLAUDE_ROWS = {
    "sonnet-5-5": (2.00, 0.10, 10.00),
    "sonnet-5": (2.00, 0.10, 10.00),
    "opus-5-5": (4.00, 0.20, 20.00),
    "opus-5": (5.00, 0.50, 25.00),
    "opus-4-6": (5.00, 0.50, 25.00),
    "opus-4-5": (5.00, 0.50, 25.00),
    "opus-4-7": (5.00, 0.50, 25.00),
    "opus-4-8": (5.00, 0.50, 25.00),
    "fable-5-2": (8.00, 0.20, 40.00),
    "mythos-5-2": (8.00, 0.20, 40.00),
    "fable-5": (10.00, 1.00, 50.00),
    "fable-5-1": (10.00, 1.00, 50.00),
    "sonnet-4-6": (3.00, 0.30, 15.00),
    "haiku-5-5": (0.10, 0.01, 0.50),
    "haiku-4-5": (1.00, 0.10, 5.00),
    "opus-4-1": (15.00, 1.50, 75.00),
    "opus-4": (15.00, 1.50, 75.00),
    "opus-3": (15.00, 1.50, 75.00),
    "sonnet-4-5": (3.00, 0.30, 15.00),
    "sonnet-4": (3.00, 0.30, 15.00),
    "sonnet-3-7": (3.00, 0.30, 15.00),
    "sonnet-3-5": (3.00, 0.30, 15.00),
    "haiku-3-5": (0.80, 0.08, 4.00),
    "haiku-3": (0.25, 0.03, 1.25),
}

MODEL_PRICING = {
    "pro": {"in": 1.25, "cache": 0.3125, "out": 10.00},
    "flash_lite": {"in": 0.10, "cache": 0.025, "out": 0.40},
    "flash": {"in": 0.30, "cache": 0.075, "out": 2.50},
    "gpt_oss": {"in": 0.15, "cache": 0.0375, "out": 0.60},
    **{k: {"in": i, "cache": c, "out": o} for k, (i, c, o) in _CLAUDE_ROWS.items()},
}

_CLAUDE_FAMILIES = ("opus", "sonnet", "haiku", "fable", "mythos")
_CURRENT_GEN = {
    "sonnet": "sonnet-5-5",
    "opus": "opus-5-5",
    "haiku": "haiku-5-5",
    "fable": "fable-5-2",
    "mythos": "mythos-5-2",
}
_FAMILY_RE = "|".join(_CLAUDE_FAMILIES)
_NEW_STYLE = re.compile(rf"^({_FAMILY_RE})(?:-(\d+)(?:-(\d{{1,2}}))?)?(?:-|$)")
_LEGACY_STYLE = re.compile(rf"^(\d+)(?:-(\d{{1,2}}))?-({_FAMILY_RE})(?:-|$)")

CACHE_WRITE_MULT_1H = 2.0
CACHE_WRITE_MULT_5M = 1.25


def cache_write_multiplier(ttl: str | None) -> float:
    """Cache-write price multiplier for a TRACKER_CACHE_TTL value: `5m` -> 1.25, else 2.0 (1h)."""
    return CACHE_WRITE_MULT_5M if (ttl or "").strip().lower() == "5m" else CACHE_WRITE_MULT_1H


def _claude_parse(model_id: str) -> tuple[str, tuple[int, int] | None] | None:
    """(family, (major, minor) or None for a bare label), or None when no Claude family parses."""
    v = str(model_id or "").strip().lower()
    v = v.split("[", 1)[0].split("@", 1)[0]
    v = re.sub(r"-v\d+(:\d+)?$", "", v)
    v = re.split(r"[./]", v)[-1]
    if v.startswith("claude-"):
        v = v[len("claude-"):]
    v = re.sub(r"-\d{8}$", "", v)
    m = _NEW_STYLE.match(v)
    if m:
        fam, major, minor = m.group(1), m.group(2), m.group(3)
    else:
        m = _LEGACY_STYLE.match(v)
        if not m:
            return None
        major, minor, fam = m.group(1), m.group(2), m.group(3)
    if major is None:
        return fam, None
    return fam, (int(major), int(minor or 0))


def _claude_tier(model_id: str) -> tuple[str, bool] | None:
    """(pricing key, unverified). An unlisted version of a known family is priced as the
    family's newest listed row and flagged unverified. None when no Claude family parses."""
    parsed = _claude_parse(model_id)
    if parsed is None:
        return None
    fam, ver = parsed
    if ver is None:
        return _CURRENT_GEN[fam], False
    key = f"{fam}-{ver[0]}" + (f"-{ver[1]}" if ver[1] else "")
    if key in _CLAUDE_ROWS:
        return key, False
    return _CURRENT_GEN[fam], True


def price_unverified(actual: str, fallback: str) -> bool:
    """True when resolve_tier priced a Claude id by its family's newest row (version not listed)."""
    for val in (actual, fallback):
        if not val:
            continue
        v = str(val).lower()
        if "gpt-oss" in v or "gpt_oss" in v:
            return False
        claude = _claude_tier(v)
        if claude:
            return claude[1]
        if "claude" in v:
            continue
        return False
    return False


def resolve_tier(actual: str, fallback: str) -> str | None:
    """Pricing key for actual, else fallback. Claude ids resolve by family and version.

    Returns None for an unpriceable Claude id (e.g. `claude-unknown`) with no usable fallback.
    """
    unpriced = False
    for val in (actual, fallback):
        if not val:
            continue
        v = str(val).lower()
        if "gpt-oss" in v or "gpt_oss" in v:
            return "gpt_oss"
        claude = _claude_tier(v)
        if claude:
            return claude[0]
        if "claude" in v:
            unpriced = True
            continue
        if "pro" in v or "neon" in v:
            return "pro"
        if "flash_lite" in v or "flash-lite" in v or "lite" in v:
            return "flash_lite"
        if "flash" in v:
            return "flash"
    return None if unpriced else "flash"


def _context_window(model_key: str) -> int:
    v = (model_key or "").lower()
    parsed = _claude_parse(v)
    if parsed is not None:
        fam, ver = parsed
        if ver is None or fam in ("fable", "mythos") or ver[0] >= 5:
            return 1000000
        if fam in ("opus", "sonnet") and ver >= (4, 6):
            return 1000000
        return 200000
    if "claude" in v:
        return 200000
    if re.search(r"gpt-oss|gpt_oss", v):
        return 128000
    return 1000000


def _count(sample: dict, *keys: str) -> int:
    for k in keys:
        val = sample.get(k)
        if isinstance(val, bool):
            continue
        if isinstance(val, (int, float)) and val >= 0:
            return int(val)
    return 0


def token_stats(sample: dict, plan_model: str, *, cache_write_mult: float = CACHE_WRITE_MULT_1H) -> dict:
    """`input` includes cache writes (gantt token-file format). `cacheWrite` (or a raw
    `cache_creation_input_tokens`) is priced at input rate x cache_write_mult."""
    actual = sample.get("model") or ""
    tier = resolve_tier(actual, plan_model)
    effective_model = actual or plan_model or ""
    window = _context_window(effective_model)

    input_t = int(sample.get("input") or 0)
    cache = int(sample.get("cacheRead") or 0)
    cache_write = _count(sample, "cacheWrite", "cache_creation_input_tokens")
    output = int(sample.get("output") or 0)
    context_used = sample.get("contextUsed")
    if context_used is None:
        context_used = input_t + cache

    if tier is None:
        est_cost = None
    else:
        rates = MODEL_PRICING[tier]
        est_cost = round(
            (
                max(0, input_t - cache_write) * rates["in"]
                + cache_write * rates["in"] * cache_write_mult
                + cache * rates["cache"]
                + output * rates["out"]
            )
            / 1e6,
            4,
        )
    denom = input_t + cache
    cache_hit = round(100 * cache / denom, 1) if denom else 0

    return {
        "input": input_t,
        "cacheRead": cache,
        "cacheWrite": cache_write,
        "output": output,
        "contextUsed": context_used,
        "model": actual or plan_model or "",
        "tier": tier,
        "contextWindow": window,
        "estCostUsd": est_cost,
        "priceUnverified": price_unverified(actual, plan_model),
        "cacheHitPct": cache_hit,
        "source": sample.get("source") or "manual",
        "turns": _nonneg_int(sample.get("turns")),
        "contextPeak": max(_nonneg_int(sample.get("contextPeak")), _nonneg_int(context_used)),
        "lastAt": sample.get("lastAt") if isinstance(sample.get("lastAt"), str) else None,
    }


def _nonneg_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


QUIET_AFTER = timedelta(minutes=15)


def last_seen(last_t: str | None, sample: dict | None) -> str | None:
    """The later of the last event time and the token sample's lastAt."""
    seen = [x for x in (last_t, (sample or {}).get("lastAt")) if isinstance(x, str) and x]
    best = None
    for x in seen:
        try:
            dt = parse_time(x)
        except ValueError:
            continue
        if best is None or dt > best[0]:
            best = (dt, x)
    return best[1] if best else None


def is_quiet(agent: dict, now: datetime) -> bool:
    """Display hint: running, but nothing seen for more than QUIET_AFTER."""
    if agent.get("state") != "running" or not agent.get("lastSeen"):
        return False
    try:
        return now - parse_time(agent["lastSeen"]) > QUIET_AFTER
    except ValueError:
        return False


def seen_label(agent: dict, now: datetime | None) -> str:
    """Short display text for lastSeen: "seen 4m", "seen 2h", plus " quiet"
    when is_quiet. Empty when there is no lastSeen or no clock."""
    seen = agent.get("lastSeen")
    if not seen or now is None:
        return ""
    try:
        secs = int((now - parse_time(seen)).total_seconds())
    except ValueError:
        return ""
    secs = max(secs, 0)
    if secs < 60:
        age = f"{secs}s"
    elif secs < 3600:
        age = f"{secs // 60}m"
    elif secs < 86400:
        age = f"{secs // 3600}h"
    else:
        age = f"{secs // 86400}d"
    return f"seen {age}" + (" quiet" if is_quiet(agent, now) else "")


def _empty_token_row() -> dict:
    return {"input": 0, "cacheRead": 0, "output": 0, "total": 0, "estCostUsd": 0.0}


def token_summary(agents: list[dict]) -> dict:
    totals = _empty_token_row()
    by_model: dict[str, dict] = {}
    by_task: dict[str, dict] = {}
    by_phase: dict[str, dict] = {}
    by_role: dict[str, dict] = {}

    for a in agents:
        tok = a.get("tokens")
        if not tok:
            continue
        inp = tok["input"]
        cache = tok["cacheRead"]
        out = tok["output"]
        total = inp + cache + out
        cost = tok["estCostUsd"]

        buckets = [
            (totals, None),
            (by_model, tok.get("model") or "unknown"),
            (by_task, a.get("id") or "unknown"),
            (by_phase, a.get("phase") or "unknown"),
            (by_role, a.get("role") or "unknown"),
        ]
        for container, key in buckets:
            if key is None:
                row = totals
            else:
                row = container.setdefault(key, _empty_token_row())
            row["input"] += inp
            row["cacheRead"] += cache
            row["output"] += out
            row["total"] += total
            if cost is None:
                row["costUnknown"] = True
            else:
                row["estCostUsd"] = round(row["estCostUsd"] + cost, 4)

    denom = totals["input"] + totals["cacheRead"]
    totals["cacheHitPct"] = round(100 * totals["cacheRead"] / denom, 1) if denom else 0
    totals["priceUnverifiedCount"] = sum(1 for a in agents if (a.get("tokens") or {}).get("priceUnverified"))

    return {"totals": totals, "byModel": by_model, "byTask": by_task, "byPhase": by_phase, "byRole": by_role}


def mean_progress(agents: list[dict]) -> float:
    if not agents:
        return 0.0
    total = sum((a.get("pct") or 0) for a in agents)
    return round(total / len(agents), 1)


# ---------------------------------------------------------------------------
# Snapshot
# ---------------------------------------------------------------------------


def reduce_snapshot(
    plan: dict | None,
    events_by_id: dict[str, list[dict]],
    checks: list[dict],
    tokens: list[dict],
    *,
    now: datetime,
    gallery: list[dict],
    artifacts: list[dict],
    loc_by_id: dict[str, int],
    root: str,
    feedback: list | None = None,
    studio: dict | None = None,
    hosts: list[dict] | None = None,
    cache_write_mult: float = CACHE_WRITE_MULT_1H,
) -> dict:
    has_plan = plan is not None
    plan = plan or {}
    plan_agents = plan.get("agents", []) or []
    plan_by_id = {a["id"]: a for a in plan_agents if isinstance(a, dict) and "id" in a}

    ordered_ids = [a["id"] for a in plan_agents if isinstance(a, dict) and "id" in a]
    seen_ids = set(ordered_ids)
    extra_ids = sorted(aid for aid in events_by_id if aid not in seen_ids)
    ordered_ids.extend(extra_ids)

    tokens_by_agent = {}
    for t in tokens:
        if isinstance(t, dict) and t.get("agent"):
            tokens_by_agent[t["agent"]] = t

    host_by_id = {h["id"]: h for h in hosts or [] if isinstance(h, dict) and h.get("id")}
    agents = []
    counts = {"queued": 0, "running": 0, "done": 0, "blocked": 0, "failed": 0}

    for aid in ordered_ids:
        row = plan_by_id.get(aid)
        events = events_by_id.get(aid, [])
        derived = derive_agent(events)

        ev_host = event_host(events)
        plan_harness = row.get("harness") if row is not None else None
        harness = event_harness(events) or (plan_harness if plan_harness in MCP_HARNESSES else None)
        plan_host = row.get("host") if row is not None else None
        if not (isinstance(plan_host, str) and ID_RE.match(plan_host)):
            plan_host = None
        if row is not None:
            name = row.get("name", aid)
            role = row.get("role", "")
            model_name = row.get("model", "")
            phase = row.get("phase", "")
            wave = row.get("wave")
            kind = row.get("kind", "agent")
            desc = row.get("desc", "")
            owns = row.get("owns", [])
            in_plan = True
        else:
            name = aid
            role = "unplanned"
            model_name = ""
            phase = ""
            wave = None
            kind = "agent"
            desc = ""
            owns = []
            in_plan = False

        sample = tokens_by_agent.get(aid)
        tok = token_stats(sample, model_name, cache_write_mult=cache_write_mult) if sample else None

        agent = {
            "id": aid,
            "name": name,
            "role": role,
            "model": model_name,
            "phase": phase,
            "wave": wave,
            "kind": kind,
            "desc": desc,
            "owns": owns,
            "inPlan": in_plan,
            "state": derived["state"],
            "buildState": BUILD_STATE_MAP[derived["state"]],
            "pct": derived["pct"],
            "lastMsg": derived["lastMsg"],
            "lastT": derived["lastT"],
            "startedAt": derived["startedAt"],
            "endedAt": derived["endedAt"],
            "eventCount": derived["eventCount"],
            "loc": loc_by_id.get(aid, 0),
            "tokens": tok,
            "lastSeen": last_seen(derived["lastT"], sample),
            "host": ev_host or plan_host,
            "moved": bool(ev_host and plan_host and ev_host != plan_host),
            "harness": harness,
        }
        mcp_info = agent_mcp(harness, host_by_id.get(ev_host or plan_host), sample)
        if mcp_info is not None:
            agent["mcp"] = mcp_info
        agents.append(agent)
        counts[derived["state"]] = counts.get(derived["state"], 0) + 1

    progress = mean_progress(agents)

    all_events = []
    for aid, evs in events_by_id.items():
        for idx, ev in enumerate(evs):
            if not isinstance(ev, dict):
                continue
            all_events.append((ev.get("t") or "", ev.get("agent") or aid, idx, ev))
    all_events.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
    feed = [e[3] for e in all_events[:120]]

    checks_sorted = sorted(
        [c for c in checks if isinstance(c, dict)],
        key=lambda c: c.get("name", ""),
    )

    snapshot = {
        "serverTime": timestr(now),
        "hash": "",
        "project": plan.get("project", ""),
        "tagline": plan.get("tagline", ""),
        "startedAt": plan.get("startedAt"),
        "appUrl": plan.get("appUrl", ""),
        "appLabel": plan.get("appLabel", ""),
        "targets": plan.get("targets", []),
        "phases": plan.get("phases", []),
        "agents": agents,
        "counts": counts,
        "progress": progress,
        "feed": feed,
        "checks": checks_sorted,
        "gallery": (gallery or [])[:100],
        "artifacts": (artifacts or [])[:100],
        "tokenSummary": token_summary(agents),
        "hosts": host_rows(hosts or [], agents),
        "hasPlan": has_plan,
        "root": root,
        "feedback": [] if feedback is None else feedback,
        "studio": studio
        if studio is not None
        else {
            "mix": {
                "melody": 0.0,
                "bubbles": 0.0,
                "magnetosphere": 0.15,
                "drone": 0.0,
                "tempo": 48,
            },
            "presetCount": 0,
        },
    }
    snapshot["hash"] = canonical_hash(snapshot)
    return snapshot


def lanes(snapshot: dict) -> list[dict]:
    """Group agents into phase rows. Agents with no phase land in `unassigned`."""
    phases = snapshot.get("phases") or []
    agents = snapshot.get("agents") or []
    rows: list[dict] = []
    seen: set[str] = set()
    for phase in phases:
        if not isinstance(phase, dict):
            continue
        pid = phase.get("id") or ""
        if not pid or pid in seen:
            continue
        seen.add(pid)
        rows.append(
            {
                "id": pid,
                "name": phase.get("name") or pid,
                "status": phase.get("status") or "",
                "agents": [],
            }
        )
    by_id = {row["id"]: row for row in rows}
    unassigned: list[dict] = []
    extras: dict[str, list[dict]] = {}
    for agent in agents:
        if not isinstance(agent, dict):
            continue
        entry = {"id": agent.get("id"), "state": agent.get("state"), "pct": agent.get("pct")}
        phase = agent.get("phase") or ""
        if not phase:
            unassigned.append(entry)
            continue
        if phase in by_id:
            by_id[phase]["agents"].append(entry)
        else:
            extras.setdefault(phase, []).append(entry)
    for pid, members in extras.items():
        rows.append({"id": pid, "name": pid, "status": "", "agents": members})
    if unassigned:
        rows.append({"id": "unassigned", "name": "unassigned", "status": "", "agents": unassigned})
    return rows


def _later(a: str | None, b: str | None) -> str | None:
    best = None
    for x in (a, b):
        if not isinstance(x, str) or not x:
            continue
        try:
            dt = parse_time(x)
        except ValueError:
            continue
        if best is None or dt > best[0]:
            best = (dt, x)
    return best[1] if best else None


def host_rows(records: list[dict], agents: list[dict]) -> list[dict]:
    """Snapshot `hosts`: each record plus `agents` (ids placed there) and
    `lastSeen` (the later of the record's `t` and its agents' lastSeen).
    `quiet` is not stored here: it depends on the clock, so topology() derives
    it from serverTime and the hash only moves when the data does."""
    by_host: dict[str, list[dict]] = {}
    for a in agents:
        if a.get("host"):
            by_host.setdefault(a["host"], []).append(a)
    rows = []
    for rec in sorted((r for r in records if isinstance(r, dict) and r.get("id")), key=lambda r: r["id"]):
        placed = by_host.get(rec["id"], [])
        seen = rec.get("t")
        for a in placed:
            seen = _later(seen, a.get("lastSeen"))
        rows.append({**rec, "mcp": rec.get("mcp") or [], "agents": [a["id"] for a in placed],
                     "lastSeen": seen})
    return rows


def _host_quiet(node: dict, now: datetime | None) -> bool:
    if now is None or node.get("kind") == "cloud" or not node.get("lastSeen"):
        return False
    try:
        return now - parse_time(node["lastSeen"]) > QUIET_AFTER
    except ValueError:
        return False


def topology(snapshot: dict) -> list[dict]:
    """The host tree. Pure. Roots: hosts with no parent, an unrecorded parent
    (`orphan`), or the smallest id of a parent cycle (`cycle`). Hosts named by
    agents but never registered appear with `registered: false`. Agents with
    no host go in a last root, `unplaced`. Children and roots are sorted by id."""
    try:
        now = parse_time(snapshot.get("serverTime") or "")
    except ValueError:
        now = None
    agents = [a for a in snapshot.get("agents") or [] if isinstance(a, dict)]
    records = {h["id"]: h for h in snapshot.get("hosts") or [] if isinstance(h, dict) and h.get("id")}

    on_host: dict[str, list[dict]] = {}
    unplaced = []
    for a in agents:
        chip = {"id": a.get("id"), "state": a.get("state"), "pct": a.get("pct")}
        if a.get("host"):
            on_host.setdefault(a["host"], []).append((chip, a.get("lastSeen")))
        else:
            unplaced.append(chip)

    nodes: dict[str, dict] = {}
    parent: dict[str, str | None] = {}
    for hid in sorted(set(records) | set(on_host)):
        rec = records.get(hid)
        seen = rec.get("lastSeen") if rec else None
        for _, s in on_host.get(hid, []):
            seen = _later(seen, s)
        node = {
            "host": hid,
            "label": (rec or {}).get("label") or "",
            "kind": (rec or {}).get("kind") or "unknown",
            "arch": (rec or {}).get("arch") or "unknown",
            "os": (rec or {}).get("os") or "other",
            "remote": bool((rec or {}).get("remote")),
            "registered": rec is not None,
            "mcp": len((rec or {}).get("mcp") or []),
            "lastSeen": seen,
            "agents": [chip for chip, _ in on_host.get(hid, [])],
            "children": [],
        }
        node["quiet"] = node["registered"] and _host_quiet(node, now)
        nodes[hid] = node
        p = (rec or {}).get("parent")
        parent[hid] = p if isinstance(p, str) and p else None

    # Orphans: a parent that is not a known node.
    for hid, p in parent.items():
        if p is not None and p not in nodes:
            nodes[hid]["orphan"] = True
            parent[hid] = None

    # Cycles: walk each chain once (white/grey/black); break each cycle at its smallest id.
    state: dict[str, int] = {}
    for start in sorted(nodes):
        path: list[str] = []
        cur: str | None = start
        while cur is not None and state.get(cur, 0) == 0:
            state[cur] = 1
            path.append(cur)
            cur = parent[cur]
        if cur is not None and state.get(cur) == 1:
            cycle = path[path.index(cur):]
            root = min(cycle)
            parent[root] = None
            nodes[root]["cycle"] = True
        for hid in path:
            state[hid] = 2

    roots = []
    for hid in sorted(nodes):
        p = parent[hid]
        (nodes[p]["children"] if p is not None else roots).append(nodes[hid])
    if unplaced:
        roots.append({"host": "unplaced", "label": "", "kind": "unknown", "arch": "unknown", "os": "other",
                      "remote": False, "registered": False, "lastSeen": None, "quiet": False,
                      "mcp": 0, "unplaced": True, "agents": unplaced, "children": []})
    return roots


def tree_lines(roots: list[dict]) -> list[str]:
    """Text form of topology(): two spaces per level. Iterative, so a deep
    chain cannot hit the recursion limit."""
    lines: list[str] = []
    stack = [(node, 0) for node in reversed(roots)]
    while stack:
        node, depth = stack.pop()
        flags = [f for f in ("remote", "quiet", "orphan", "cycle") if node.get(f)]
        if not node.get("registered") and not node.get("unplaced"):
            flags.append("unregistered")
        head = node["host"] if node.get("unplaced") else f"{node['host']} {node['kind']} {node['arch']} {node['os']}"
        chips = ", ".join(
            f"{a['id']}({a.get('state')}{'' if a.get('pct') is None else ' ' + str(a['pct']) + '%'})"
            for a in node.get("agents") or []
        )
        if node.get("mcp"):
            flags.append(f"mcp:{node['mcp']}")
        lines.append("  " * depth + " ".join([head, *flags]) + (f"  {chips}" if chips else ""))
        stack.extend((child, depth + 1) for child in reversed(node.get("children") or []))
    return lines


def canonical_hash(snapshot: dict) -> str:
    d = {k: v for k, v in snapshot.items() if k not in ("serverTime", "hash", "root")}
    data = json.dumps(d, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Safety helpers
# ---------------------------------------------------------------------------


def safe_href(url: str) -> str | None:
    if not isinstance(url, str) or url == "":
        return None
    if url.startswith("https://") or url.startswith("http://"):
        return url
    if url.startswith("/") and not url.startswith("//"):
        return url
    return None


# ---------------------------------------------------------------------------
# Task import
# ---------------------------------------------------------------------------


def normalize_tasks(raw: object) -> list[dict]:
    if isinstance(raw, dict):
        items = raw.get("tasks", [])
    elif isinstance(raw, list):
        items = raw
    else:
        items = []

    if not items:
        raise ValidationError("empty_tasks", "task list is empty")

    seen: set[str] = set()
    out = []
    for item in items:
        extra: dict = {}
        if isinstance(item, dict):
            tid = item.get("id")
            title = item.get("title", "")
            model_name = item.get("model", "")
            if item.get("host") is not None:
                extra["host"] = validate_id(item.get("host"), field="host")
            if item.get("target") is not None:
                extra["target"] = validate_target(item.get("target"))
        elif isinstance(item, (list, tuple)):
            tid = item[0] if len(item) > 0 else None
            title = item[1] if len(item) > 1 else ""
            model_name = item[2] if len(item) > 2 else ""
        else:
            raise ValidationError("bad_id", f"invalid task item {item!r}")

        validate_id(tid, field="task id")
        if tid in seen:
            raise ValidationError("duplicate_id", f"duplicate task id {tid}")
        seen.add(tid)
        out.append({"id": tid, "title": title or "", "model": model_name or "", **extra})
    return out


# ---------------------------------------------------------------------------
# Manifest compilation
# ---------------------------------------------------------------------------

_HEADING_RE = re.compile(r"^## (.*)$")


def _split_sections(text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    heading = None
    body_lines: list[str] = []
    for line in text.splitlines():
        m = _HEADING_RE.match(line)
        if m:
            if heading is not None:
                sections.append((heading, "\n".join(body_lines)))
            heading = m.group(1).strip()
            body_lines = []
        else:
            if heading is not None:
                body_lines.append(line)
    if heading is not None:
        sections.append((heading, "\n".join(body_lines)))
    return sections


def _render(text: str, *, id_: str, name: str, model_name: str, owns: list[str], root: str) -> str:
    owns_str = ", ".join(f"`{o}`" for o in owns)
    return (
        text.replace("{{id}}", id_)
        .replace("{{name}}", name)
        .replace("{{model}}", model_name)
        .replace("{{owns}}", owns_str)
        .replace("{{root}}", root)
    )


def compile_manifest(
    text: str,
    *,
    root: str,
    prior: dict | None,
    phase_overrides: dict[str, str],
    now: datetime,
) -> tuple[dict, list[tuple[str, str]]]:
    sections = _split_sections(text)
    phase_overrides = phase_overrides or {}

    preamble = None
    meta: dict[str, str] = {}
    role_bodies: dict[str, str] = {}
    agent_sections: list[tuple[str, str]] = []

    for heading, body in sections:
        if heading == "@preamble":
            preamble = body
        elif heading == "@meta":
            for line in body.splitlines():
                line = line.strip()
                if not line or ":" not in line:
                    continue
                key, _, value = line.partition(":")
                meta[key.strip()] = value.strip()
        elif heading.startswith("@role:"):
            role = heading[len("@role:"):].strip()
            role_bodies[role] = role_bodies.get(role, "") + body
        elif heading.startswith("@"):
            continue
        else:
            agent_sections.append((heading, body))

    if preamble is None:
        raise ValidationError("bad_manifest", "manifest is missing ## @preamble")

    seen_ids: set[str] = set()
    manifest_agents: dict[str, dict] = {}
    order: list[str] = []
    prompts: list[tuple[str, str]] = []

    for heading, body in agent_sections:
        parts = [p.strip() for p in heading.split("|")]
        if len(parts) != 5:
            raise ValidationError("bad_manifest", f"bad agent heading: {heading!r}")
        id_, model_name, phase, role, name = parts
        validate_id(id_, field="agent id")

        if id_ in seen_ids:
            raise ValidationError("duplicate_id", f"duplicate agent id {id_}")
        seen_ids.add(id_)

        body_lines = body.split("\n")
        first = None
        rest_idx = 0
        for i, ln in enumerate(body_lines):
            if ln.strip() == "":
                continue
            first = ln.strip()
            rest_idx = i + 1
            break
        if first is None or not first.startswith("owns:"):
            raise ValidationError("bad_manifest", f"agent {id_} body must start with 'owns:'")
        owns_part = first[len("owns:"):].strip()
        owns = [o.strip() for o in owns_part.split(",") if o.strip()]
        task_text = "\n".join(body_lines[rest_idx:]).strip()

        rendered_name = _render(name, id_=id_, name=name, model_name=model_name, owns=owns, root=root)
        rendered_task = _render(task_text, id_=id_, name=rendered_name, model_name=model_name, owns=owns, root=root)

        role_body = role_bodies.get(role, "")
        rendered_role_body = _render(role_body, id_=id_, name=rendered_name, model_name=model_name, owns=owns, root=root)
        rendered_preamble = _render(preamble, id_=id_, name=rendered_name, model_name=model_name, owns=owns, root=root)

        agent = {
            "id": id_,
            "name": rendered_name,
            "role": role,
            "model": model_name,
            "phase": phase,
            "wave": None,
            "kind": "agent",
            "desc": rendered_task,
            "owns": owns,
        }
        manifest_agents[id_] = agent
        order.append(id_)

        body_parts = [rendered_preamble.strip()]
        if rendered_role_body.strip():
            body_parts.append(rendered_role_body.strip())
        body_parts.append(rendered_task)
        prompt_body = "\n\n".join(p for p in body_parts if p)
        prompts.append((f"docs/swarm/prompts/{id_}.md", prompt_body))

    prior = prior or {}
    if prior:
        plan = dict(prior)
    else:
        plan = {
            "project": "",
            "tagline": "",
            "startedAt": timestr(now),
            "appUrl": "",
            "appLabel": "",
            "targets": [["core", "Core"]],
            "phases": [],
            "agents": [],
        }

    for key in ("project", "tagline", "appUrl", "appLabel"):
        if key in meta:
            plan[key] = meta[key]

    prior_phases = prior.get("phases") if prior else None
    if prior_phases:
        phases = [dict(p) for p in prior_phases]
        for p in phases:
            pid = p.get("id")
            if pid in phase_overrides:
                p["status"] = phase_overrides[pid]
    else:
        distinct_phase_ids = []
        for aid in order:
            pid = manifest_agents[aid]["phase"]
            if pid and pid not in distinct_phase_ids:
                distinct_phase_ids.append(pid)
        phases = []
        for pid in distinct_phase_ids:
            status = phase_overrides.get(pid, "pending")
            phases.append({"id": pid, "name": pid, "status": status, "startedAt": None, "endedAt": None})
    plan["phases"] = phases

    prior_agents = prior.get("agents", []) if prior else []
    final_agents: list[dict] = []
    seen_final: set[str] = set()
    for a in prior_agents:
        aid = a.get("id")
        if aid in manifest_agents:
            merged = dict(manifest_agents[aid])
            if a.get("wave") is not None:
                merged["wave"] = a.get("wave")
            final_agents.append(merged)
        else:
            final_agents.append(a)
        seen_final.add(aid)
    for aid in order:
        if aid not in seen_final:
            final_agents.append(manifest_agents[aid])

    plan["agents"] = final_agents

    return plan, prompts
