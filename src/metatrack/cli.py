"""CLI adapter: argv parsing and dispatch to commands."""

from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

from metatrack import commands, model
from metatrack import mcp as mcp_mod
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
from metatrack.store import Store

PROG = "meta-track"

_SUBCOMMAND_WORDS = frozenset(
    {
        "init",
        "event",
        "set",
        "check",
        "phase",
        "tokens",
        "show",
        "import-tasks",
        "plan",
        "serve",
        "tui",
        "gui",
        "events",
        "app",
        "docs",
        "preset",
        "feedback",
        "scrape",
        "sessions",
        "host",
        "hosts",
        "mcp",
        "link",
        "record",
        "recordings",
        "--init",
        "--check",
        "--phase",
        "--tokens",
    }
)

_ALIASES = {
    "--init": "init",
    "--check": "check",
    "--phase": "phase",
    "--tokens": "tokens",
}

_DEFAULT_SERVE_HOST = "127.0.0.1"
_DEFAULT_SERVE_PORT = 4780

_HELP = f"""usage: {PROG} [--root DIR] [--json] <command> ...

Unified build/swarm tracker CLI. Persistence lives under <root>/.tracker/.

Global options (before or after the subcommand):
  --root DIR   project root (else $TRACKER_ROOT, else cwd)
  --json       print the command result as JSON on stdout
  --url URL    client mode: send commands to a tracker server (else $TRACKER_URL).
               Loopback only (reach a remote server through `ssh -R`).
  --allow-insecure-url  allow a non-loopback URL; warns on every call
  -h, --help   show this help and exit; after a command, nothing is run

Commands:
  init [NAME] [--force]
  event AGENT STATE [PCT] MSG... [--harness NAME]
                           NAME: claude|antigravity|gemini|cursor|codex|grok|pi|opencode
                           (else $TRACKER_HARNESS, else claude when CLAUDECODE=1)
  set ID pending|running|done|failed [NOTE...] [--force] [--harness NAME]
  check NAME pass|fail|running|skip [DETAIL...]
  phase ID pending|active|done
  tokens AGENT INPUT CACHE_READ OUTPUT [CONTEXT_USED] [MODEL]
  show
  events AGENT
  import-tasks FILE
  plan --manifest FILE [--out REL] [--phase id=status,...]
  app URL [LABEL]          URL '-' clears appUrl
  docs [REL]
  preset list
  preset save --name NAME --episode ID [--scale ID]
  preset delete NAME
  feedback [--status open|ack]
  feedback add TEXT [--target SEL]
  feedback ack ID
  scrape [ID] [--force]    transcript token counts (TRACKER_AGY_HOME, TRACKER_CLAUDE_HOMES)
  sessions [--here]        recent Antigravity and Claude Code sessions
  link ID --harness antigravity|claude --session SESSION   (only these two have transcripts)
  host                     this machine: arch, OS, VM or container (writes nothing)
  host register [--as ID] [--parent ID] [--label TEXT]
  host add ID --kind cloud|metal|vm|container [--parent ID] [--label TEXT]
  host rm ID
  host scan [--parent ID]  register running docker/podman containers and libvirt VMs
  hosts [--tree]           registered hosts, or the host tree with agents (mcp:N = servers)
  mcp [--harness H]        MCP servers in harness config files on this machine (writes nothing,
                           runs nothing; never reads args, env, headers or full URLs)
  record start [--label TEXT] | stop | status | tick
  record export ID [--out PATH] [--source auto|shots|states] [--force]
  record config [--max-hours H] [--max-mb N] [--total-gb N] [--audio on|off] [--bitrate N]
                [--chunk-sec N] [--states on|off] [--state-every N] [--shots on|off]
                [--shot-every N] [--shot-width N] [--shot-quality Q] [--shot-max-kb N] [--reset]
  recordings               list recordings, newest first
  recordings rm ID
  serve [--host HOST] [--port PORT] [--scrape-every SECONDS] [--allow-host NAME]...
                           --allow-host: extra Host header name to accept (DNS-rebinding guard)
  tui, gui

Gantt-style aliases: --init, --check, --phase, --tokens.
Agent shorthand: {PROG} AGENT STATE [PCT] MSG... (not when AGENT is a command word).

serve defaults to {_DEFAULT_SERVE_HOST}:{_DEFAULT_SERVE_PORT}. There is no auth.
"""


def parse_serve_bind(args: list[str]) -> tuple[str, int]:
    """Parse serve bind flags without starting a listener (TC-S01)."""
    host = _DEFAULT_SERVE_HOST
    port = _DEFAULT_SERVE_PORT
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--host" and i + 1 < len(args):
            host = args[i + 1]
            i += 2
            continue
        if tok == "--port" and i + 1 < len(args):
            port = int(args[i + 1])
            i += 2
            continue
        if tok.startswith("--host="):
            host = tok.split("=", 1)[1]
            i += 1
            continue
        if tok.startswith("--port="):
            port = int(tok.split("=", 1)[1])
            i += 1
            continue
        i += 1
    return host, port


# These take free text, where a later "--help" is part of the message.
_TEXT_COMMANDS = frozenset({"event", "set", "check", "--check", "feedback"})


def _wants_help(rest: list[str]) -> bool:
    """True when -h/--help asks for help, so the command must not run."""
    head = rest[0]
    if head in _TEXT_COMMANDS or head not in _SUBCOMMAND_WORDS | {"-h", "--help"}:
        rest = rest[:3]
    return "-h" in rest or "--help" in rest


def _strip_globals(argv: list[str]) -> tuple[Path | None, bool, list[str]]:
    root: Path | None = None
    use_json = False
    rest: list[str] = []
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok in ("-h", "--help"):
            rest.append(tok)
            i += 1
            continue
        if tok == "--root":
            if i + 1 >= len(argv):
                raise ValidationError("bad_id", "missing value for --root")
            root = Path(argv[i + 1])
            i += 2
            continue
        if tok.startswith("--root="):
            root = Path(tok.split("=", 1)[1])
            i += 1
            continue
        if tok == "--json":
            use_json = True
            i += 1
            continue
        rest.append(tok)
        i += 1
    return root, use_json, rest


def _resolve_root(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    env = os.environ.get("TRACKER_ROOT")
    if env:
        return Path(env)
    return Path.cwd()


def _exit_code(exc: TrackerError) -> int:
    if isinstance(exc, (ValidationError, NotFound, InvalidTransition)):
        return 1
    if isinstance(exc, (CorruptPlan, LockTimeout, StorageError, PathEscape)):
        return 2
    return 1


def _emit_error(exc: TrackerError) -> None:
    print(f"{PROG}: {exc.code}: {exc.message}", file=sys.stderr)


def _emit_result(result: object, *, use_json: bool) -> None:
    if use_json:
        print(json.dumps(result, separators=(",", ":"), sort_keys=True))
        return
    if not isinstance(result, dict):
        return
    if "agents" in result:
        for agent in result["agents"]:
            print(
                f"{agent.get('id')} {agent.get('buildState')} {agent.get('host') or '-'} "
                f"{agent.get('name')} {agent.get('lastMsg', '')}"
            )
            line = mcp_mod.usage_line(agent.get("mcp"))
            if line:
                print(f"  {line}")
        return
    if "servers" in result and "errors" in result:
        for s in result["servers"]:
            what = s["command"] if s["transport"] == "stdio" else s["urlHost"]
            print(f"{s['harness']} {s['scope']} {s['name']} {s['transport']} {what or '-'}"
                  + ("" if s["enabled"] else " off"))
        for err in result["errors"]:
            print(f"error {err['harness']} {err['source']} {err['code']}")
        return
    if "content" in result:
        text = result["content"]
        print(text, end="" if text.endswith("\n") else "\n")
        return
    if "docs" in result:
        for row in result["docs"]:
            print(f"{row['path']} {row['title']}")
        return
    if "episodes" in result and "presets" in result:
        for row in result["presets"]:
            print(row.get("name", ""))
        for row in result["episodes"]:
            print(f"episode {row['id']} {row['scale']}")
        return
    if "feedback" in result and isinstance(result["feedback"], list):
        for row in result["feedback"]:
            print(f"{row.get('id', '')} {row.get('status', '')} {row.get('text', '')}")
        return
    if "sessions" in result and isinstance(result["sessions"], list):
        for row in result["sessions"]:
            flag = " active" if row.get("active") else ""
            print(f"{row.get('updatedAt') or '-'} {row['harness']} {row['session']}{flag} "
                  f"{row.get('workspace') or '-'} {row.get('title') or ''}".rstrip())
        for err in result.get("errors", []):
            print(f"error {err['harness']} {err['code']}", file=sys.stderr)
        return
    if "written" in result and "skipped" in result:
        for aid in result["written"]:
            print(f"{aid} written")
        for aid in result.get("unchanged", []):
            print(f"{aid} unchanged")
        for row in result["skipped"]:
            print(f"{row['id']} skipped {row['reason']}")


def _mib(n: int) -> str:
    return f"{n / 1048576:.1f} MiB"


def _hms(sec: float) -> str:
    sec = int(max(0, sec))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def _recording_line(m: dict, now) -> str:
    from datetime import datetime

    def parse(t):
        return datetime.fromisoformat(t.replace("Z", "+00:00"))

    start = parse(m["startedAt"])
    end = parse(m["stoppedAt"]) if m.get("stoppedAt") else now
    return (f"{m['id']} {m['startedAt']} {_hms((end - start).total_seconds())} {_mib(m['bytes'])} "
            f"{m.get('stopReason') or 'active'} audio={m['audioChunks']} shots={m['shots']} states={m['states']}")


def _onoff(raw: str, flag: str) -> bool:
    if raw not in ("on", "off"):
        raise ValidationError("bad_config", f"{flag} must be on or off")
    return raw == "on"


def _num(raw: str, flag: str, conv=float) -> float:
    try:
        return conv(raw)
    except ValueError:
        raise ValidationError("bad_config", f"{flag} needs a number") from None


_CONFIG_FLAGS = (
    ("--max-hours", "maxDurationSec", lambda r, f: int(_num(r, f) * 3600)),
    ("--max-mb", "maxBytes", lambda r, f: int(_num(r, f) * 1048576)),
    ("--total-gb", "maxTotalBytes", lambda r, f: int(_num(r, f) * 1073741824)),
    ("--audio", "audio", _onoff),
    ("--bitrate", "audioBitrate", lambda r, f: int(_num(r, f, int))),
    ("--chunk-sec", "chunkSec", lambda r, f: int(_num(r, f, int))),
    ("--states", "states", _onoff),
    ("--state-every", "stateEverySec", lambda r, f: int(_num(r, f, int))),
    ("--shots", "shots", _onoff),
    ("--shot-every", "shotEverySec", lambda r, f: int(_num(r, f, int))),
    ("--shot-width", "shotMaxWidth", lambda r, f: int(_num(r, f, int))),
    ("--shot-quality", "shotQuality", lambda r, f: _num(r, f)),
    ("--shot-max-kb", "shotMaxBytes", lambda r, f: int(_num(r, f) * 1024)),
)


def _export_line(result: dict) -> str:
    from metatrack import recording as rec_mod

    audio = ", audio" if result.get("hasAudio") else ""
    return (
        f"{result['path']} ({rec_mod._size(result['bytes'])}, "
        f"{result['source']}, {result['frames']} frames{audio})"
    )


def _record_cmd(store, args: list[str], now, use_json: bool) -> dict:
    action = args[0] if args else "status"
    rest = list(args[1:])
    if action == "start":
        label = _take_opt(rest, "--label") or ""
        result = commands.record_start(store, label=label, now=now)
        line = f"{result['recording']['id']} started"
    elif action == "stop":
        result = commands.record_stop(store, now=now)
        r = result["recording"]
        line = f"{r['id']} stopped {r.get('stopReason')}"
    elif action == "status":
        result = commands.record_status(store, now=now)
        line = result["line"]
    elif action == "tick":
        meta = commands.record_tick(store, now=now)
        result = {"recording": meta}
        line = (f"{meta['id']} states={meta['states']}" if meta else "not recording")
    elif action == "export":
        out_opt = _take_opt(rest, "--out")
        source = _take_opt(rest, "--source") or "auto"
        force = _pop_flag(rest, "--force")
        if not rest:
            raise ValidationError("bad_id", "record export requires ID")
        if len(rest) > 1:
            raise ValidationError("bad_command", f"unexpected arguments: {' '.join(rest[1:])}")
        result = commands.record_export(store, rest[0], out_opt, source=source, force=force)
        line = _export_line(result)
    elif action == "config":
        reset = _pop_flag(rest, "--reset")
        changes: dict = {}
        for flag, key, conv in _CONFIG_FLAGS:
            raw = _take_opt(rest, flag)
            if raw is not None:
                changes[key] = conv(raw, flag)
        if rest:
            raise ValidationError("bad_config", f"unexpected arguments: {' '.join(rest)}")
        if changes or reset:
            result = commands.set_recording_config(store, changes, reset=reset, now=now)
        else:
            result = {"config": commands.recording_config(store)}
        line = "\n".join(f"{k} {str(v).lower() if isinstance(v, bool) else v}"
                         for k, v in result["config"].items())
    else:
        raise ValidationError("bad_command", f"unknown record command {action!r}")
    if use_json:
        _emit_result(result, use_json=True)
    else:
        print(line)
    return result


def _mcp_cmd(args: list[str], root) -> dict:
    rest = list(args)
    harness = _take_opt(rest, "--harness")
    if rest:
        raise ValidationError("bad_command", f"unexpected argument {rest[0]!r}")
    result = commands.discover_mcp(root)
    if harness is not None:
        commands.validate_harness(harness)
        result = {"servers": [s for s in result["servers"] if s["harness"] == harness],
                  "errors": [e for e in result["errors"] if e["harness"] == harness]}
    return result


def _is_int(token: str) -> bool:
    if not token or (token[0] == "-" and len(token) == 1):
        return False
    try:
        int(token)
        return True
    except ValueError:
        return False


def _parse_event_tail(tokens: list[str]) -> tuple[str, str, int | None, str]:
    if len(tokens) < 2:
        raise ValidationError("bad_state", "event requires AGENT STATE [PCT] MSG...")
    agent, state = tokens[0], tokens[1]
    tail = tokens[2:]
    pct: int | None = None
    if tail and _is_int(tail[0]):
        pct = int(tail[0])
        tail = tail[1:]
    msg = " ".join(tail)
    return agent, state, pct, msg


def _pop_flag(args: list[str], name: str) -> bool:
    if name in args:
        args.remove(name)
        return True
    return False


def _take_opt(args: list[str], flag: str) -> str | None:
    for i, tok in enumerate(args):
        if tok == flag and i + 1 < len(args):
            val = args[i + 1]
            del args[i : i + 2]
            return val
        if tok.startswith(f"{flag}="):
            val = tok.split("=", 1)[1]
            del args[i]
            return val
    return None


def _parse_phase_overrides(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    out: dict[str, str] = {}
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValidationError("bad_status", f"bad --phase entry {part!r}")
        pid, status = part.split("=", 1)
        out[pid.strip()] = status.strip()
    return out


def _dispatch(store: Store, use_json: bool, rest: list[str]) -> int:
    if not rest:
        raise ValidationError("bad_state", "missing command")

    head = rest[0]

    if head in _SUBCOMMAND_WORDS:
        cmd = _ALIASES.get(head, head)
        args = rest[1:]
    else:
        cmd = "event"
        args = rest

    now = system_now()

    try:
        if cmd == "init":
            force = _pop_flag(args, "--force")
            name = args[0] if args else ""
            result = commands.init_project(store, name, force=force, now=now)

        elif cmd == "event":
            args = list(args)
            harness = commands.local_harness(_take_opt(args, "--harness"))
            agent, state, pct, msg = _parse_event_tail(args)
            result = commands.record_event(store, agent, state, pct, msg, now=now,
                                           host=commands.local_host_id(), harness=harness)

        elif cmd == "set":
            args = list(args)
            force = _pop_flag(args, "--force")
            harness = commands.local_harness(_take_opt(args, "--harness"))
            if len(args) < 2:
                raise ValidationError("bad_state", "set requires ID and state")
            task_id, state = args[0], args[1]
            note = " ".join(args[2:])
            result = commands.set_task(store, task_id, state, note, now=now,
                                       host=commands.local_host_id(), harness=harness, force=force)

        elif cmd == "check":
            if len(args) < 2:
                raise ValidationError("bad_status", "check requires NAME and status")
            name, status = args[0], args[1]
            detail = " ".join(args[2:])
            result = commands.record_check(store, name, status, detail, now=now)

        elif cmd == "phase":
            if len(args) < 2:
                raise ValidationError("bad_status", "phase requires ID and status")
            phase_id, status = args[0], args[1]
            result = commands.set_phase(store, phase_id, status, now=now)

        elif cmd == "tokens":
            if len(args) < 4:
                raise ValidationError("bad_number", "tokens requires AGENT INPUT CACHE_READ OUTPUT")
            agent = args[0]
            input_t, cache, output = int(args[1]), int(args[2]), int(args[3])
            rest_tok = args[4:]
            context: int | None = None
            model_name = ""
            if rest_tok:
                if _is_int(rest_tok[0]):
                    context = int(rest_tok[0])
                    model_name = rest_tok[1] if len(rest_tok) > 1 else ""
                else:
                    model_name = rest_tok[0]
            result = commands.record_tokens(
                store,
                agent,
                input_t,
                cache,
                output,
                context,
                model_name,
                now=now,
            )

        elif cmd == "show":
            result = commands.snapshot(store, now=now)
            _emit_result(result, use_json=use_json)
            return 0

        elif cmd == "events":
            if not args:
                raise ValidationError("bad_id", "events requires AGENT")
            result = commands.agent_events(store, args[0])

        elif cmd == "import-tasks":
            if not args:
                raise ValidationError("empty_tasks", "import-tasks requires FILE")
            path = Path(args[0])
            raw = json.loads(path.read_text(encoding="utf-8"))
            result = commands.import_tasks(store, raw, now=now)

        elif cmd == "plan":
            manifest_path = _take_opt(args, "--manifest")
            if manifest_path is None:
                raise ValidationError("bad_manifest", "plan requires --manifest FILE")
            out_dir = _take_opt(args, "--out") or "docs/swarm/prompts"
            phase_raw = _take_opt(args, "--phase")
            if args:
                raise ValidationError("bad_manifest", f"unexpected arguments: {' '.join(args)}")
            text = Path(manifest_path).read_text(encoding="utf-8")
            overrides = _parse_phase_overrides(phase_raw)
            result = commands.apply_manifest(
                store, text, phase_overrides=overrides, now=now, out_dir=out_dir
            )

        elif cmd == "app":
            if not args:
                raise ValidationError("bad_url", "app requires URL")
            url = args[0]
            if url == "-":
                url = ""
            label = " ".join(args[1:])
            result = commands.set_app(store, url, label, now=now)

        elif cmd == "docs":
            if args:
                result = commands.read_doc(store, args[0])
            else:
                result = commands.list_docs(store)
            _emit_result(result, use_json=use_json)
            return 0

        elif cmd == "preset":
            action = args[0] if args else "list"
            if action == "list":
                result = commands.list_presets(store)
            elif action == "save":
                rest = args[1:]
                name = _take_opt(rest, "--name")
                episode = _take_opt(rest, "--episode")
                scale = _take_opt(rest, "--scale")
                preset = {"name": name, "episode": episode}
                if scale:
                    preset["scale"] = scale
                result = commands.save_preset(store, preset, now=now)
            elif action == "delete":
                if len(args) < 2:
                    raise ValidationError("bad_preset", "preset delete requires NAME")
                result = commands.delete_preset(store, " ".join(args[1:]), now=now)
            else:
                raise ValidationError("bad_preset", f"unknown preset command {action!r}")
            _emit_result(result, use_json=use_json)
            return 0

        elif cmd == "host" and args:
            action, rest = args[0], args[1:]
            if action == "register":
                as_id = _take_opt(rest, "--as")
                parent = _take_opt(rest, "--parent")
                label = _take_opt(rest, "--label")
                result = commands.register_local_host(store, as_id=as_id, parent=parent, label=label, now=now,
                                                      root=store.root)
                line = f"{result['host']['id']} registered {result['host']['kind']} {result['host']['arch']}"
            elif action == "add":
                kind = _take_opt(rest, "--kind")
                parent = _take_opt(rest, "--parent")
                label = _take_opt(rest, "--label") or ""
                if len(rest) != 1 or not kind:
                    raise ValidationError("bad_host", "host add requires ID and --kind")
                result = commands.add_host(store, rest[0], kind, parent=parent, label=label, now=now)
                line = f"{rest[0]} added {kind}"
            elif action == "scan":
                parent = _take_opt(rest, "--parent")
                if rest:
                    raise ValidationError("bad_host", f"unexpected argument {rest[0]!r}")
                result = commands.scan_host(store, parent=parent, now=now)
                line = "\n".join([f"{h} registered" for h in result["hosts"]]
                                  + [f"error {e['tool']} {e['code']}" for e in result["errors"]]) or "nothing found"
            elif action == "rm":
                if len(rest) != 1:
                    raise ValidationError("bad_host", "host rm requires ID")
                result = commands.remove_host(store, rest[0], now=now)
                line = f"{rest[0]} removed"
            else:
                raise ValidationError("bad_command", f"unknown host command {action!r}")
            if use_json:
                _emit_result(result, use_json=True)
            else:
                print(line)
            return 0

        elif cmd == "mcp":
            _emit_result(_mcp_cmd(args, store.root), use_json=use_json)
            return 0

        elif cmd == "hosts":
            tree = _pop_flag(args, "--tree")
            snap = commands.snapshot(store, now=now)
            if tree:
                roots = model.topology(snap)
                if use_json:
                    _emit_result({"topology": roots}, use_json=True)
                else:
                    for line in model.tree_lines(roots):
                        print(line)
            elif use_json:
                _emit_result({"hosts": snap["hosts"]}, use_json=True)
            else:
                for h in snap["hosts"]:
                    print(f"{h['id']} {h.get('kind')} {h.get('arch')} {h.get('os')} "
                          f"parent={h.get('parent') or '-'} agents={','.join(h['agents']) or '-'}")
            return 0

        elif cmd == "host":
            result = commands.host_facts()
            if use_json:
                _emit_result(result, use_json=True)
            else:
                print(f"id {result['id'] or '-'}")
                for key, val in result["host"].items():
                    print(f"{key} {'-' if val is None else str(val).lower() if isinstance(val, bool) else val}")
            return 0

        elif cmd == "record":
            result = _record_cmd(store, args, now, use_json)
            return 0

        elif cmd == "recordings":
            if args and args[0] == "rm":
                if len(args) != 2:
                    raise ValidationError("bad_id", "recordings rm requires ID")
                result = commands.record_delete(store, args[1], now=now)
                if use_json:
                    _emit_result(result, use_json=True)
                else:
                    print(f"{args[1]} removed")
                return 0
            if args:
                raise ValidationError("bad_command", f"unknown recordings argument {args[0]!r}")
            result = commands.list_recordings(store)
            if use_json:
                _emit_result(result, use_json=True)
            else:
                for m in result["recordings"]:
                    print(_recording_line(m, now))
                cap = result["config"]["maxTotalBytes"]
                print(f"total {_mib(result['totalBytes'])} of {_mib(cap)}, {len(result['recordings'])} recordings")
            return 0

        elif cmd == "scrape":
            rest = list(args)
            force = "--force" in rest
            rest = [a for a in rest if a != "--force"]
            if len(rest) > 1:
                raise ValidationError("bad_id", "scrape takes at most one agent id")
            result = commands.scrape(store, agent_id=rest[0] if rest else None, force=force, now=now)
            _emit_result(result, use_json=use_json)
            return 0

        elif cmd == "sessions":
            rest = list(args)
            here = "--here" in rest
            rest = [a for a in rest if a != "--here"]
            if rest:
                raise ValidationError("bad_id", f"unexpected argument {rest[0]!r}")
            result = commands.list_sessions(store, here=here)
            _emit_result(result, use_json=use_json)
            return 0

        elif cmd == "link":
            rest = list(args)
            harness = _take_opt(rest, "--harness")
            session = _take_opt(rest, "--session")
            if len(rest) != 1 or not harness or not session:
                raise ValidationError("bad_id", "link requires ID --harness H --session S")
            result = commands.link_session(store, rest[0], harness, session, now=now)
            if not use_json:
                print(f"{rest[0]} linked {harness} {session}")

        elif cmd == "feedback":
            if args and args[0] == "ack":
                if len(args) < 2:
                    raise NotFound("unknown_feedback", "feedback ack requires ID")
                result = commands.ack_feedback(store, args[1], now=now)
            elif args and args[0] == "add":
                rest = args[1:]
                target = _take_opt(rest, "--target") or ""
                text = " ".join(rest)
                result = commands.add_feedback(
                    store, text, target=target, surface="cli", viewport="", now=now
                )
            else:
                status = "open"
                if args and args[0] == "--status":
                    if len(args) < 2 or args[1] not in ("open", "ack"):
                        raise ValidationError("bad_status", "status must be open or ack")
                    status = args[1]
                elif args:
                    raise ValidationError("bad_status", f"unknown feedback command {args[0]!r}")
                result = commands.list_feedback(store, status=status)
            _emit_result(result, use_json=use_json)
            return 0

        elif cmd == "serve":
            every_raw = _take_opt(args, "--scrape-every")
            allow_hosts = []
            while (extra := _take_opt(args, "--allow-host")) is not None:
                allow_hosts.append(extra)
            host, port = parse_serve_bind(args)
            from metatrack.web import SCRAPE_EVERY_MIN, start_scraper
            from metatrack.web import serve as web_serve

            every = None
            if every_raw is not None:
                try:
                    every = int(every_raw)
                except ValueError:
                    every = -1
                if every < SCRAPE_EVERY_MIN:
                    raise ValidationError("bad_number", f"--scrape-every must be an integer >= {SCRAPE_EVERY_MIN}")

            # web.serve starts a daemon thread and returns so tests can use the port.
            # The CLI has to stay up or that thread dies with the process.
            bound = web_serve(store, host, port, allow_hosts=tuple(allow_hosts))
            if every is not None:
                start_scraper(store, every)
            from metatrack.web import start_recorder

            start_recorder(store)
            print(f"http://{host}:{bound}/", flush=True)
            try:
                threading.Event().wait()
            except KeyboardInterrupt:
                return 0
            return 0

        elif cmd == "tui":
            from metatrack.tui import run_tui

            run_tui(store)
            return 0

        elif cmd == "gui":
            from metatrack.gui import run_gui

            run_gui(store)
            return 0

        else:
            raise ValidationError("bad_state", f"unknown command {cmd!r}")

        if use_json:
            print(json.dumps(result, separators=(",", ":"), sort_keys=True))
        return 0

    except TrackerError as exc:
        _emit_error(exc)
        return _exit_code(exc)


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    try:
        explicit_root, use_json, rest = _strip_globals(argv)
    except TrackerError as exc:
        _emit_error(exc)
        return _exit_code(exc)

    try:
        url, allow_insecure, rest = _strip_client_flags(rest)
    except TrackerError as exc:
        _emit_error(exc)
        return _exit_code(exc)
    if not rest or _wants_help(rest):
        print(_HELP, end="")
        return 0

    if url is None:
        url = os.environ.get("TRACKER_URL") or None
    root = _resolve_root(explicit_root)
    if url is not None:
        from metatrack import client as client_mod

        try:
            cl = client_mod.Client(url, host_id=commands.local_host_id(), allow_insecure=allow_insecure)
        except TrackerError as exc:
            _emit_error(exc)
            return _exit_code(exc)
        return _dispatch_remote(cl, root, use_json, rest)

    store = Store(root)
    return _dispatch(store, use_json, rest)

# -- client mode (Wave F step 3, ADR-003) -------------------------------------


def _strip_client_flags(argv: list[str]) -> tuple[str | None, bool, list[str]]:
    url: str | None = None
    allow = False
    rest: list[str] = []
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--url":
            if i + 1 >= len(argv):
                raise ValidationError("bad_url", "missing value for --url")
            url = argv[i + 1]
            i += 2
            continue
        if tok.startswith("--url="):
            url = tok.split("=", 1)[1]
            i += 1
            continue
        if tok == "--allow-insecure-url":
            allow = True
            i += 1
            continue
        rest.append(tok)
        i += 1
    return url, allow, rest


_LOCAL_ONLY = frozenset({"init", "plan", "serve", "tui", "gui", "docs", "preset", "recordings"})


def _remote_scrape(cl, root: Path, agent_id: str | None, force: bool) -> dict:
    """Parse transcripts here and post counts only. Transcript text never leaves."""
    from metatrack import transcripts
    from metatrack.client import seg

    path = "/api/scrape/links" + (f"?id={seg(agent_id)}" if agent_id else "")
    links = cl.get(path)["agents"]
    homes = transcripts.homes_from_env(os.environ)
    samples: list[dict] = []
    skipped: list[dict] = []
    for agent in links:
        if not transcripts._linked(agent):
            skipped.append({"id": agent["id"], "reason": "no_link"})
            continue
        if agent.get("source") not in (None, "transcript") and not force:
            skipped.append({"id": agent["id"], "reason": "manual"})
            continue
        sample, reason = transcripts.read_counts(root, agent, homes=homes)
        if reason:
            skipped.append({"id": agent["id"], "reason": reason})
        else:
            samples.append(sample)
    result = cl.post("/api/scrape/samples", {"samples": samples, "force": force})
    result["skipped"] = skipped + list(result.get("skipped") or [])
    return result


def _dispatch_remote(cl, root: Path, use_json: bool, rest: list[str]) -> int:
    """The same commands, posted to the server's existing routes."""
    from metatrack.client import seg

    head = rest[0]
    if head in _SUBCOMMAND_WORDS:
        cmd, args = _ALIASES.get(head, head), rest[1:]
    else:
        cmd, args = "event", rest
    host_id = cl.host_id

    try:
        if cmd in _LOCAL_ONLY:
            raise ValidationError("not_remote", f"{cmd} is not available in client mode (--url / TRACKER_URL)")
        line = None
        if cmd == "event":
            args = list(args)
            harness = commands.local_harness(_take_opt(args, "--harness"))
            agent, state, pct, msg = _parse_event_tail(args)
            body = {"agent": agent, "state": state, "pct": pct, "msg": msg, "host": host_id}
            if harness is not None:
                body["harness"] = harness
            result = cl.post("/api/event", body)
        elif cmd == "set":
            args = list(args)
            harness = commands.local_harness(_take_opt(args, "--harness"))
            if len(args) < 2:
                raise ValidationError("bad_state", "set requires ID and state")
            body = {"id": args[0], "state": args[1], "note": " ".join(args[2:]), "host": host_id}
            if harness is not None:
                body["harness"] = harness
            result = cl.post("/api/set", body)
        elif cmd == "check":
            if len(args) < 2:
                raise ValidationError("bad_status", "check requires NAME and status")
            result = cl.post("/api/check", {"name": args[0], "status": args[1], "detail": " ".join(args[2:])})
        elif cmd == "phase":
            if len(args) < 2:
                raise ValidationError("bad_status", "phase requires ID and status")
            result = cl.post("/api/phase", {"id": args[0], "status": args[1]})
        elif cmd == "tokens":
            if len(args) < 4:
                raise ValidationError("bad_number", "tokens requires AGENT INPUT CACHE_READ OUTPUT")
            try:
                nums = [int(a) for a in args[1:4]]
            except ValueError:
                raise ValidationError("bad_number", "token counts must be integers") from None
            body = {"agent": args[0], "input": nums[0], "cacheRead": nums[1], "output": nums[2],
                    "contextUsed": None, "model": ""}
            tail = args[4:]
            if tail and _is_int(tail[0]):
                body["contextUsed"] = int(tail[0])
                tail = tail[1:]
            if tail:
                body["model"] = tail[0]
            result = cl.post("/api/tokens", body)
        elif cmd == "show":
            _emit_result(cl.get("/api/state"), use_json=use_json)
            return 0
        elif cmd == "events":
            if not args:
                raise ValidationError("bad_id", "events requires AGENT")
            result = cl.get("/api/agent/" + seg(args[0]))
        elif cmd == "import-tasks":
            if not args:
                raise ValidationError("empty_tasks", "import-tasks requires FILE")
            result = cl.post("/api/import-tasks", json.loads(Path(args[0]).read_text(encoding="utf-8")))
        elif cmd == "app":
            if not args:
                raise ValidationError("bad_url", "app requires URL")
            result = cl.post("/api/app", {"url": "" if args[0] == "-" else args[0], "label": " ".join(args[1:])})
        elif cmd == "link":
            rest2 = list(args)
            harness = _take_opt(rest2, "--harness")
            session = _take_opt(rest2, "--session")
            if len(rest2) != 1 or not harness or not session:
                raise ValidationError("bad_id", "link requires ID --harness H --session S")
            result = cl.post("/api/link", {"id": rest2[0], "harness": harness, "session": session})
            line = f"{rest2[0]} linked {harness} {session}"
        elif cmd == "scrape":
            rest2 = [a for a in args if a != "--force"]
            if len(rest2) > 1:
                raise ValidationError("bad_id", "scrape takes at most one agent id")
            result = _remote_scrape(cl, root, rest2[0] if rest2 else None, "--force" in args)
            _emit_result(result, use_json=use_json)
            return 0
        elif cmd == "sessions":
            # This machine's sessions: nothing is sent.
            rest2 = [a for a in args if a != "--here"]
            if rest2:
                raise ValidationError("bad_id", f"unexpected argument {rest2[0]!r}")
            _emit_result(commands.list_sessions(Store(root), here="--here" in args), use_json=use_json)
            return 0
        elif cmd == "host" and args:
            action, rest2 = args[0], args[1:]
            if action != "register":
                raise ValidationError("not_remote", f"host {action} is not available in client mode")
            as_id = _take_opt(rest2, "--as")
            parent = _take_opt(rest2, "--parent")
            label = _take_opt(rest2, "--label")
            if rest2:
                raise ValidationError("bad_host", f"unexpected argument {rest2[0]!r}")
            host, _via = commands.local_host_record(as_id=as_id, parent=parent, label=label, root=root)
            result = cl.post("/api/host", {"host": host})
            line = f"{result['host']['id']} registered {result['host']['kind']} {result['host']['arch']} remote"
        elif cmd == "host":
            return _dispatch(Store(root), use_json, rest)  # facts only; writes nothing
        elif cmd == "mcp":
            # This machine's config files: nothing is sent.
            _emit_result(_mcp_cmd(args, root), use_json=use_json)
            return 0
        elif cmd == "hosts":
            tree = _pop_flag(args, "--tree")
            snap = cl.get("/api/state")
            if tree:
                roots = model.topology(snap)
                if use_json:
                    _emit_result({"topology": roots}, use_json=True)
                else:
                    for ln in model.tree_lines(roots):
                        print(ln)
            elif use_json:
                _emit_result({"hosts": snap.get("hosts", [])}, use_json=True)
            else:
                for h in snap.get("hosts", []):
                    print(f"{h['id']} {h.get('kind')} {h.get('arch')} {h.get('os')} "
                          f"parent={h.get('parent') or '-'} agents={','.join(h.get('agents') or []) or '-'}")
            return 0
        elif cmd == "record":
            action = args[0] if args else ""
            if action == "start":
                rest2 = args[1:]
                label = _take_opt(rest2, "--label") or ""
                result = cl.post("/api/recordings/start", {"label": label})
                line = f"{result['recording']['id']} recording"
            elif action == "stop":
                result = cl.post("/api/recordings/stop", {})
                line = f"{result['recording']['id']} stopped"
            elif action == "status":
                result = cl.get("/api/recordings")
                line = f"recording {result['active']}" if result.get("active") else "not recording"
            elif action == "export":
                rest2 = list(args[1:])
                out_opt = _take_opt(rest2, "--out")
                source = _take_opt(rest2, "--source") or "auto"
                force = _pop_flag(rest2, "--force")
                if not rest2:
                    raise ValidationError("bad_id", "record export requires ID")
                if len(rest2) > 1:
                    raise ValidationError("bad_command", f"unexpected arguments: {' '.join(rest2[1:])}")
                rec_id = rest2[0]
                if source not in ("auto", "shots", "states"):
                    raise ValidationError("bad_source", f"source must be auto, shots, or states; got {source!r}")
                if out_opt is None and not model.ID_RE.match(rec_id):
                    raise NotFound("unknown_recording", f"unknown recording {rec_id!r}")
                dest = Path(out_opt) if out_opt is not None else (Path.cwd() / f"{rec_id}.mp4")
                dl = cl.download(f"/api/recordings/{seg(rec_id)}/mp4?source={seg(source)}", dest, force=force)
                hdrs = dl["headers"]
                try:
                    frames = int(hdrs.get("x-metatrack-frames", "0"))
                except ValueError:
                    frames = 0
                result = {
                    "id": rec_id,
                    "path": str(dest),
                    "bytes": dl["bytes"],
                    "source": hdrs.get("x-metatrack-source", source),
                    "frames": frames,
                    "hasAudio": hdrs.get("x-metatrack-audio") == "1",
                }
                line = _export_line(result)
            else:
                raise ValidationError("not_remote", f"record {action or '(none)'} is not available in client mode")
        elif cmd == "feedback":
            if args and args[0] == "ack":
                if len(args) < 2:
                    raise NotFound("unknown_feedback", "feedback ack requires ID")
                result = cl.post("/api/feedback/ack", {"id": args[1]})
            elif args and args[0] == "add":
                rest2 = args[1:]
                target = _take_opt(rest2, "--target") or ""
                result = cl.post("/api/feedback", {"text": " ".join(rest2), "target": target})
            elif args:
                raise ValidationError("not_remote", "feedback filters are not available in client mode")
            else:
                result = cl.get("/api/feedback")
            _emit_result(result, use_json=use_json)
            return 0
        else:
            raise ValidationError("not_remote", f"{cmd} is not available in client mode")

        if use_json:
            print(json.dumps(result, separators=(",", ":"), sort_keys=True))
        elif line:
            print(line)
        return 0
    except TrackerError as exc:
        _emit_error(exc)
        return _exit_code(exc)
