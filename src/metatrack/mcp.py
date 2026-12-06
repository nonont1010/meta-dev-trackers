"""Wave H: which MCP servers a harness has configured. Config files only.

Reads harness config files and keeps, per server, just: harness, scope, source
(shown as ~/... or ./...), name, transport, command basename, URL host name,
and enabled. `args`, `env`, `headers`, `cwd`, tokens, full URLs and every other
key are never read into a record. Starts no process and opens no connection.

`discover(root, environ=...)` never raises because one file is bad: each problem
becomes an error row `{harness, source, code}`.
"""

from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit

MCP_HARNESSES = ("antigravity", "claude", "codex", "cursor", "gemini", "grok", "opencode", "pi")
SCOPES = ("user", "local", "project")
TRANSPORTS = ("stdio", "http", "sse", "unknown")

MAX_FILE = 1024 * 1024
MAX_PER_FILE = 256
MAX_TOTAL = 1024
NAME_CAP = 128
COMMAND_CAP = 64
SOURCE_CAP = 256
HOST_CAP = 253
USED_CAP = 64

_STDIO_TYPES = ("stdio", "local")
_HTTP_TYPES = ("http", "streamable-http", "streamablehttp", "remote")
_URL_KEYS = ("url", "httpUrl", "serverUrl")
_SPLIT_PATH = re.compile(r"[/\\]")


# -- cleaning (shared with hosts.validate_host_record and transcripts) --------


def clean_name(value: object, cap: int = NAME_CAP) -> str:
    """Printable text only (control characters removed), cut to `cap`."""
    if not isinstance(value, str):
        return ""
    return "".join(c for c in value if c.isprintable()).strip()[:cap]


def _basename(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    tail = _SPLIT_PATH.split(value.strip())[-1]
    return clean_name(tail, COMMAND_CAP) or None


def _url_host(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        host = urlsplit(value.strip()).hostname
    except ValueError:
        return None
    host = clean_name(host or "", HOST_CAP).lower()
    return host or None


def _safe_source(value: object) -> str | None:
    if not isinstance(value, str) or not value or len(value) > SOURCE_CAP or not value.isprintable():
        return None
    if value.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", value):
        return None
    return value


def clean_record(raw: object) -> dict | None:
    """One server record with only the spec fields, or None when it is bad."""
    if not isinstance(raw, Mapping):
        return None
    harness, scope, transport = raw.get("harness"), raw.get("scope"), raw.get("transport")
    if harness not in MCP_HARNESSES or scope not in SCOPES or transport not in TRANSPORTS:
        return None
    source = _safe_source(raw.get("source"))
    name = clean_name(raw.get("name"))
    enabled = raw.get("enabled", True)
    if source is None or not name or not isinstance(enabled, bool):
        return None
    command = raw.get("command")
    if command is not None:
        command = _basename(command) if isinstance(command, str) else None
    url_host = raw.get("urlHost")
    if url_host is not None:
        if (not isinstance(url_host, str) or len(url_host) > HOST_CAP or not url_host.isprintable()
                or re.search(r"[/@?#\s]", url_host)):
            url_host = None
    return {"harness": harness, "scope": scope, "source": source, "name": name,
            "transport": transport, "command": command, "urlHost": url_host or None,
            "enabled": enabled}


def clean_records(raw: object) -> list[dict]:
    """A list of records: bad ones dropped, at most MAX_TOTAL kept."""
    if not isinstance(raw, (list, tuple)):
        return []
    out: list[dict] = []
    for item in raw:
        rec = clean_record(item)
        if rec is not None:
            out.append(rec)
            if len(out) >= MAX_TOTAL:
                break
    return out


def clean_used(raw: object) -> dict[str, int]:
    """`{server: calls}`: cleaned names, non-negative ints, at most USED_CAP."""
    if not isinstance(raw, Mapping):
        raise ValueError("mcp must be an object")
    out: dict[str, int] = {}
    for key, val in raw.items():
        name = clean_name(key)
        if not name or isinstance(val, bool) or not isinstance(val, int) or val < 0 or val > 2**53:
            raise ValueError("mcp counts must be non-negative integers")
        out[name] = val
        if len(out) > USED_CAP:
            raise ValueError("mcp lists too many servers")
    return out


def usage_line(agent_mcp: object) -> str:
    """The `mcp:` text every surface shows: used servers with counts, then the
    other configured ones. Empty when there is nothing to show."""
    if not isinstance(agent_mcp, Mapping):
        return ""
    used = agent_mcp.get("used") or {}
    configured = agent_mcp.get("configured") or []
    parts = [f"{n}({c})" for n, c in sorted(used.items())] if isinstance(used, Mapping) else []
    parts += [n for n in configured if isinstance(n, str) and n not in used]
    return "mcp: " + ", ".join(parts) if parts else ""


# -- JSONC ----------------------------------------------------------------------


def strip_jsonc(text: str) -> str:
    """Drop `//` and `/* */` comments outside strings, then commas that sit
    just before `}` or `]`."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == '"':
                    j += 1
                    break
                j += 1
            out.append(text[i:j])
            i = j
        elif c == "/" and text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif c == "/" and text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
        else:
            out.append(c)
            i += 1
    stripped = "".join(out)
    out2: list[str] = []
    pending: list[str] = []  # a comma and the whitespace after it
    i, n = 0, len(stripped)
    while i < n:
        c = stripped[i]
        if c == '"':
            j = i + 1
            while j < n:
                if stripped[j] == "\\":
                    j += 2
                    continue
                if stripped[j] == '"':
                    j += 1
                    break
                j += 1
            out2.extend(pending)
            pending = []
            out2.append(stripped[i:j])
            i = j
            continue
        if pending:
            if c.isspace():
                pending.append(c)
                i += 1
                continue
            if c in "}]":
                out2.extend(pending[1:])  # drop the comma
            else:
                out2.extend(pending)
            pending = []
        if c == ",":
            pending = [c]
        else:
            out2.append(c)
        i += 1
    out2.extend(pending)
    return "".join(out2)


# -- parsing one server ----------------------------------------------------------


def _transport(cfg: Mapping) -> str:
    typ = cfg.get("type")
    if isinstance(typ, str) and typ:
        t = typ.strip().lower()
        if t in _STDIO_TYPES:
            return "stdio"
        if t in _HTTP_TYPES:
            return "http"
        if t == "sse":
            return "sse"
        return "unknown"
    if cfg.get("command") is not None:
        return "stdio"
    if any(isinstance(cfg.get(k), str) for k in _URL_KEYS):
        return "http"
    return "unknown"


def _parse_server(name: object, cfg: object, harness: str, scope: str, source: str) -> dict | None:
    if not isinstance(cfg, Mapping):
        return None
    clean = clean_name(name)
    if not clean:
        return None
    transport = _transport(cfg)
    command = url_host = None
    if transport == "stdio":
        cmd = cfg.get("command")
        if isinstance(cmd, list):
            cmd = cmd[0] if cmd else None
        command = _basename(cmd)
    elif transport in ("http", "sse"):
        for key in _URL_KEYS:
            if isinstance(cfg.get(key), str):
                url_host = _url_host(cfg[key])
                break
    enabled = not (cfg.get("disabled") is True or cfg.get("enabled") is False)
    return {"harness": harness, "scope": scope, "source": source, "name": clean,
            "transport": transport, "command": command, "urlHost": url_host, "enabled": enabled}


# -- discovery ------------------------------------------------------------------


class _Run:
    def __init__(self, root: Path, environ: Mapping[str, str]) -> None:
        self.root = root
        self.env = environ
        home = environ.get("TRACKER_MCP_HOME") or environ.get("HOME") or ""
        self.home = Path(home) if home else Path.home()
        self.servers: list[dict] = []
        self.errors: list[dict] = []
        self.seen_files: set[tuple[str, str]] = set()
        self.full = False

    def label(self, path: Path, env_name: str | None = None, base: Path | None = None) -> str:
        """~/... under the home, ./... under the root, else $ENV/... or a bare file name."""
        for prefix, anchor in (("~", self.home), (".", self.root)):
            try:
                rel = path.relative_to(anchor)
            except ValueError:
                continue
            return f"{prefix}/{rel.as_posix()}"
        if env_name and base is not None:
            try:
                return f"${env_name}/{path.relative_to(base).as_posix()}"
            except ValueError:
                pass
        return f"?/{path.name}"

    def error(self, harness: str, source: str, code: str) -> None:
        row = {"harness": harness, "source": source, "code": code}
        if row not in self.errors:
            self.errors.append(row)

    def load(self, path: Path, harness: str, source: str, fmt: str) -> object | None:
        """The parsed file, or None (missing is silent; other failures add an error)."""
        try:
            real = os.path.realpath(path)
            if (harness, real) in self.seen_files:
                return None
            if not os.path.isfile(path):
                return None
            self.seen_files.add((harness, real))
            if os.stat(path).st_size > MAX_FILE:
                self.error(harness, source, "too_large")
                return None
            with open(path, "rb") as f:
                data = f.read(MAX_FILE + 1)
        except OSError:
            self.error(harness, source, "unreadable")
            return None
        if len(data) > MAX_FILE:
            self.error(harness, source, "too_large")
            return None
        try:
            text = data.decode("utf-8-sig")
            if fmt == "toml":
                return tomllib.loads(text)
            if fmt == "jsonc":
                try:
                    return json.loads(text)
                except ValueError:
                    return json.loads(strip_jsonc(text))
            return json.loads(text)
        except (ValueError, RecursionError):  # JSONDecodeError, TOMLDecodeError, UnicodeDecodeError
            self.error(harness, source, "bad_config")
            return None

    def add_servers(self, table: object, harness: str, scope: str, source: str,
                    disabled: frozenset[str] = frozenset()) -> None:
        if not isinstance(table, Mapping):
            return
        taken = 0
        for name, cfg in table.items():
            if self.full:
                return
            if taken >= MAX_PER_FILE:
                self.error(harness, source, "too_many")
                return
            if len(self.servers) >= MAX_TOTAL:
                self.full = True
                self.error(harness, source, "too_many")
                return
            rec = _parse_server(name, cfg, harness, scope, source)
            if rec is None:
                continue
            if rec["name"] in disabled or (isinstance(name, str) and name in disabled):
                rec["enabled"] = False
            self.servers.append(rec)
            taken += 1

    def simple(self, harness: str, path: Path, scope: str, key: str, fmt: str = "json",
               env_name: str | None = None, base: Path | None = None) -> None:
        source = self.label(path, env_name, base)
        doc = self.load(path, harness, source, fmt)
        if isinstance(doc, Mapping):
            self.add_servers(doc.get(key), harness, scope, source)


def _claude_files(run: _Run) -> list[tuple[Path, str | None, Path | None]]:
    files: list[tuple[Path, str | None, Path | None]] = [(run.home / ".claude.json", None, None)]
    cfg = run.env.get("CLAUDE_CONFIG_DIR")
    if cfg:
        base = Path(cfg)
        files.append((base / ".claude.json", "CLAUDE_CONFIG_DIR", base))
    try:
        for p in sorted(run.home.glob(".claude-*")):
            if p.is_dir():
                files.append((p / ".claude.json", None, None))
    except OSError:
        pass
    return files


def _claude(run: _Run) -> None:
    root_real = os.path.realpath(run.root)
    disabled: set[str] = set()
    for path, env_name, base in _claude_files(run):
        source = run.label(path, env_name, base)
        doc = run.load(path, "claude", source, "json")
        if not isinstance(doc, Mapping):
            continue
        run.add_servers(doc.get("mcpServers"), "claude", "user", source)
        projects = doc.get("projects")
        if not isinstance(projects, Mapping):
            continue
        for key, entry in projects.items():
            if not isinstance(key, str) or not isinstance(entry, Mapping):
                continue
            try:
                if os.path.realpath(key) != root_real:
                    continue
            except (OSError, ValueError):
                continue
            run.add_servers(entry.get("mcpServers"), "claude", "local", source)
            dis = entry.get("disabledMcpjsonServers")
            if isinstance(dis, list):
                disabled.update(clean_name(d) for d in dis if isinstance(d, str))
    path = run.root / ".mcp.json"
    source = run.label(path)
    doc = run.load(path, "claude", source, "json")
    if isinstance(doc, Mapping):
        run.add_servers(doc.get("mcpServers"), "claude", "project", source, frozenset(disabled))


def discover(root: str | os.PathLike, *, environ: Mapping[str, str] | None = None) -> dict:
    """`{"servers": [...], "errors": [...]}` for this machine and project root."""
    env = os.environ if environ is None else environ
    run = _Run(Path(root), env)
    home, rt = run.home, run.root
    xdg = Path(env["XDG_CONFIG_HOME"]) if env.get("XDG_CONFIG_HOME") else home / ".config"
    codex = Path(env["CODEX_HOME"]) if env.get("CODEX_HOME") else home / ".codex"

    steps = [
        lambda: _claude(run),
        lambda: run.simple("antigravity", home / ".gemini/antigravity/mcp_config.json", "user", "mcpServers"),
        lambda: run.simple("antigravity", home / ".gemini/antigravity-cli/mcp_config.json", "user", "mcpServers"),
        lambda: run.simple("gemini", home / ".gemini/settings.json", "user", "mcpServers"),
        lambda: run.simple("gemini", rt / ".gemini/settings.json", "project", "mcpServers"),
        lambda: run.simple("cursor", home / ".cursor/mcp.json", "user", "mcpServers"),
        lambda: run.simple("cursor", rt / ".cursor/mcp.json", "project", "mcpServers"),
        lambda: run.simple("codex", codex / "config.toml", "user", "mcp_servers", "toml",
                           "CODEX_HOME" if env.get("CODEX_HOME") else None, codex),
        lambda: run.simple("codex", rt / ".codex/config.toml", "project", "mcp_servers", "toml"),
        lambda: run.simple("grok", home / ".grok/config.toml", "user", "mcp_servers", "toml"),
        lambda: run.simple("grok", rt / ".grok/config.toml", "project", "mcp_servers", "toml"),
        lambda: run.simple("pi", home / ".pi/agent/mcp.json", "user", "mcpServers"),
        lambda: run.simple("pi", rt / ".pi/mcp.json", "project", "mcpServers"),
    ]
    for ext in ("json", "jsonc"):
        steps.append(lambda ext=ext: run.simple(
            "opencode", xdg / f"opencode/opencode.{ext}", "user", "mcp", "jsonc",
            "XDG_CONFIG_HOME" if env.get("XDG_CONFIG_HOME") else None, xdg))
    for ext in ("json", "jsonc"):
        steps.append(lambda ext=ext: run.simple("opencode", rt / f"opencode.{ext}", "project", "mcp", "jsonc"))
    for step in steps:
        try:
            step()
        except Exception:  # one harness never stops the others
            continue
    run.servers.sort(key=lambda s: (s["harness"], s["scope"], s["name"], s["source"]))
    run.errors.sort(key=lambda e: (e["harness"], e["source"], e["code"]))
    return {"servers": run.servers, "errors": run.errors}
