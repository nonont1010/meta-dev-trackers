"""TC-MCP01, 03, 04, 06, 07. MCP discovery, bounds, transcript counts, snapshot join."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

from metatrack import commands, mcp, model, transcripts
from metatrack.errors import ValidationError
from metatrack.store import Store

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "mcp"
NOW = datetime(2026, 12, 2, 15, 0, 0, tzinfo=timezone.utc)


def put(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def jdump(path: Path, obj) -> Path:
    return put(path, json.dumps(obj))


@pytest.fixture
def world(tmp_path):
    home, root = tmp_path / "home", tmp_path / "proj"
    home.mkdir()
    root.mkdir()
    return home, root, {"TRACKER_MCP_HOME": str(home), "HOME": str(home)}


def by(result, harness, name):
    return next(s for s in result["servers"] if s["harness"] == harness and s["name"] == name)


def test_tc_mcp01_every_harness_shape(world):
    home, root, env = world
    jdump(home / ".claude.json", {"mcpServers": {
        "fs": {"command": "/usr/bin/npx", "args": ["x"]},
        "web": {"type": "http", "url": "https://user:pw@Example.com:8443/a?b=1"},
        "ev": {"type": "sse", "url": "http://events.example.org/sse"},
        "off": {"command": "C:\\tools\\srv.exe", "disabled": True}}})
    jdump(root / ".mcp.json", {"mcpServers": {"proj": {"command": "py"}}})
    jdump(home / ".gemini/antigravity/mcp_config.json", {"mcpServers": {"agy": {"command": "agy-mcp"}}})
    jdump(home / ".gemini/antigravity-cli/mcp_config.json", {"mcpServers": {"agycli": {"serverUrl": "https://a.test/x"}}})
    jdump(home / ".gemini/settings.json", {"mcpServers": {"gem": {"httpUrl": "https://g.test/"}}})
    jdump(root / ".gemini/settings.json", {"mcpServers": {"gemp": {"command": "g"}}})
    jdump(home / ".cursor/mcp.json", {"mcpServers": {"cur": {"url": "https://c.test"}}})
    jdump(root / ".cursor/mcp.json", {"mcpServers": {"curp": {"command": "c", "disabled": True}}})
    put(home / ".codex/config.toml", '[mcp_servers.cdx]\ncommand = "codex-mcp"\nargs = ["a"]\n'
        '[mcp_servers.cdxoff]\nurl = "https://cx.test/mcp"\nenabled = false\n')
    put(root / ".codex/config.toml", '[mcp_servers.cdxp]\ncommand = "p"\n')
    put(home / ".grok/config.toml", '[mcp_servers.grk]\ncommand = "grok-mcp"\nenabled = false\n')
    put(root / ".grok/config.toml", '[mcp_servers.grkp]\nurl = "https://gr.test"\n')
    jdump(home / ".pi/agent/mcp.json", {"mcpServers": {"pi1": {"command": "pi-mcp"}}})
    jdump(root / ".pi/mcp.json", {"mcpServers": {"pip": {"url": "https://pi.test"}}})
    put(home / ".config/opencode/opencode.jsonc",
        '{"mcp": {"oc-local": {"type": "local", "command": ["/opt/bin/oc", "--flag"]},\n'
        '"oc-remote": {"type": "remote", "url": "https://oc.test/mcp", "enabled": false}}}')
    jdump(root / "opencode.json", {"mcp": {"ocp": {"type": "local", "command": ["x"]}}})

    got = mcp.discover(root, environ=env)
    assert got["errors"] == []
    assert len(got["servers"]) == 21
    key = lambda s: (s["harness"], s["scope"], s["name"], s["source"])
    assert got["servers"] == sorted(got["servers"], key=key)
    assert by(got, "claude", "fs") == {
        "harness": "claude", "scope": "user", "source": "~/.claude.json", "name": "fs",
        "transport": "stdio", "command": "npx", "urlHost": None, "enabled": True}
    web = by(got, "claude", "web")
    assert (web["transport"], web["urlHost"], web["command"]) == ("http", "example.com", None)
    assert by(got, "claude", "ev")["transport"] == "sse"
    off = by(got, "claude", "off")
    assert (off["command"], off["enabled"]) == ("srv.exe", False)
    assert by(got, "claude", "proj")["scope"] == "project"
    assert by(got, "claude", "proj")["source"] == "./.mcp.json"
    assert by(got, "antigravity", "agycli")["urlHost"] == "a.test"
    assert by(got, "gemini", "gem")["transport"] == "http"
    assert by(got, "gemini", "gemp")["source"] == "./.gemini/settings.json"
    assert by(got, "cursor", "curp")["enabled"] is False
    assert by(got, "codex", "cdx")["command"] == "codex-mcp"
    assert by(got, "codex", "cdxoff")["enabled"] is False
    assert by(got, "codex", "cdxp")["scope"] == "project"
    assert by(got, "grok", "grk")["enabled"] is False
    assert by(got, "grok", "grkp")["urlHost"] == "gr.test"
    assert by(got, "pi", "pip")["scope"] == "project"
    assert by(got, "opencode", "oc-local")["command"] == "oc"
    assert by(got, "opencode", "oc-local")["transport"] == "stdio"
    rem = by(got, "opencode", "oc-remote")
    assert (rem["transport"], rem["enabled"], rem["urlHost"]) == ("http", False, "oc.test")
    assert by(got, "opencode", "ocp")["source"] == "./opencode.json"
    for s in got["servers"]:
        assert not s["source"].startswith("/")
        assert set(s) == {"harness", "scope", "source", "name", "transport", "command", "urlHost", "enabled"}


def test_name_cleaning_and_unknown_transport(world):
    home, root, env = world
    jdump(home / ".cursor/mcp.json", {"mcpServers": {
        "a\x1b[31mb" + "z" * 200: {"command": "x"}, "odd": {"type": "websocket", "url": "ws://h"}, "bare": {}}})
    got = mcp.discover(root, environ=env)
    names = [s["name"] for s in got["servers"]]
    assert all(len(n) <= 128 and n.isprintable() for n in names)
    assert by(got, "cursor", "odd")["transport"] == "unknown"
    assert by(got, "cursor", "odd")["urlHost"] is None
    assert by(got, "cursor", "bare")["transport"] == "unknown"


def test_env_dirs_honored(world, tmp_path):
    home, root, env = world
    cfg, cdx, xdg = tmp_path / "cc", tmp_path / "cdx", tmp_path / "xdg"
    jdump(cfg / ".claude.json", {"mcpServers": {"a": {"command": "a"}}})
    jdump(home / ".claude-work/.claude.json", {"mcpServers": {"b": {"command": "b"}}})
    put(cdx / "config.toml", '[mcp_servers.c]\ncommand = "c"\n')
    jdump(xdg / "opencode/opencode.json", {"mcp": {"d": {"type": "local", "command": ["d"]}}})
    got = mcp.discover(root, environ={**env, "CLAUDE_CONFIG_DIR": str(cfg), "CODEX_HOME": str(cdx),
                                      "XDG_CONFIG_HOME": str(xdg)})
    assert {s["name"] for s in got["servers"]} == {"a", "b", "c", "d"}
    assert by(got, "claude", "b")["source"] == "~/.claude-work/.claude.json"
    for s in got["servers"]:
        assert not s["source"].startswith("/") and str(tmp_path) not in s["source"]


def test_tc_mcp03_bad_files_and_bounds(world):
    home, root, env = world
    put(home / ".claude.json", "{not json")
    put(home / ".codex/config.toml", "[mcp_servers\n")
    put(home / ".gemini/settings.json", " " * (2 * 1024 * 1024))
    put(home / ".config/opencode/opencode.jsonc", """{
  // comment with "quotes"
  "mcp": {
    "u": {"type": "remote", "url": "https://x.test//path", /* inline */ "enabled": true,},
    "s//x": {"type": "local", "command": ["a",],},
  },
}""")
    jdump(home / ".cursor/mcp.json", {"mcpServers": {"ok": {"command": "c"}, "str": "nope", "lst": [1]}})
    jdump(home / ".pi/agent/mcp.json", {"mcpServers": {f"s{i:03}": {"command": "c"} for i in range(300)}})
    unreadable = put(home / ".grok/config.toml", "[mcp_servers.g]\ncommand='x'\n")
    unreadable.chmod(0)
    try:
        got = mcp.discover(root, environ=env)
    finally:
        unreadable.chmod(0o644)
    codes = {(e["harness"], e["code"]) for e in got["errors"]}
    assert ("claude", "bad_config") in codes
    assert ("codex", "bad_config") in codes
    assert ("gemini", "too_large") in codes
    assert ("pi", "too_many") in codes
    if os.geteuid() != 0:
        assert ("grok", "unreadable") in codes
    assert {e["code"] for e in got["errors"]} <= {"bad_config", "too_large", "unreadable", "too_many"}
    for e in got["errors"]:
        assert set(e) == {"harness", "source", "code"} and not e["source"].startswith("/")
    assert by(got, "opencode", "u")["urlHost"] == "x.test"
    assert by(got, "opencode", "s//x")["command"] == "a"
    assert [s["name"] for s in got["servers"] if s["harness"] == "cursor"] == ["ok"]
    assert len([s for s in got["servers"] if s["harness"] == "pi"]) == 256


def test_total_cap_1024(world):
    home, root, env = world
    for h, rel in (("cursor", ".cursor/mcp.json"), ("pi", ".pi/agent/mcp.json"),
                   ("gemini", ".gemini/settings.json"), ("antigravity", ".gemini/antigravity/mcp_config.json"),
                   ("claude", ".claude.json")):
        jdump(home / rel, {"mcpServers": {f"s{i}": {"command": "c"} for i in range(256)}})
    got = mcp.discover(root, environ=env)
    assert len(got["servers"]) == 1024
    assert any(e["code"] == "too_many" for e in got["errors"])


def test_strip_jsonc_keeps_strings():
    text = '{"a": "x // y /* z */", "b": [1, 2,], // tail\n "c": "p,}" ,}'
    assert json.loads(mcp.strip_jsonc(text)) == {"a": "x // y /* z */", "b": [1, 2], "c": "p,}"}


def test_tc_mcp04_claude_projects_symlink_and_disabled(world, tmp_path):
    home, root, env = world
    link = tmp_path / "link-to-proj"
    link.symlink_to(root, target_is_directory=True)
    jdump(home / ".claude.json", {"projects": {
        str(link): {"mcpServers": {"loc": {"command": "l"}}, "disabledMcpjsonServers": ["p2"]},
        str(tmp_path / "other"): {"mcpServers": {"nope": {"command": "n"}}}}})
    jdump(root / ".mcp.json", {"mcpServers": {"p1": {"command": "a"}, "p2": {"command": "b"}}})
    got = mcp.discover(root, environ=env)
    assert by(got, "claude", "loc")["scope"] == "local"
    assert by(got, "claude", "loc")["source"] == "~/.claude.json"
    assert not [s for s in got["servers"] if s["name"] == "nope"]
    assert by(got, "claude", "p1")["enabled"] is True
    assert by(got, "claude", "p2")["enabled"] is False


def test_root_equal_home_reads_each_file_once(world):
    home, _root, env = world
    jdump(home / ".gemini/settings.json", {"mcpServers": {"g": {"command": "g"}}})
    got = mcp.discover(home, environ=env)
    assert len([s for s in got["servers"] if s["name"] == "g"]) == 1


def test_tc_mcp06_parse_claude_counts_dedupe_by_block_id():
    lines = (FIX / "claude-mcp.jsonl").read_text().splitlines(keepends=True)
    got = transcripts.parse_claude(lines)
    assert got["mcp"] == {"codegraph": 1, "plugin_x_y": 1}
    assert "SECRET-CANARY" not in json.dumps(got)


def test_tc_mcp06_scrape_stores_mcp(tmp_path):
    root = tmp_path / "p"
    store = Store(root)
    root.mkdir()
    commands.init_project(store, "P", force=True, now=NOW)
    sample = {"agent": "a1", "input": 1, "output": 2, "mcp": {"codegraph": 3}}
    clean = transcripts.clean_sample(sample)
    assert clean["mcp"] == {"codegraph": 3}
    res = transcripts.accept_samples(store, [], now=NOW)
    assert res["written"] == []
    plan = store.load_plan()
    plan["agents"].append({"id": "a1", "name": "a1", "role": "", "model": "", "phase": "", "wave": None,
                           "kind": "agent", "owns": [], "desc": ""})
    store.save_plan(plan)
    res = transcripts.accept_samples(store, [sample], now=NOW)
    assert res["written"] == ["a1"]
    assert store.read_tokens()[0]["mcp"] == {"codegraph": 3}


@pytest.mark.parametrize("bad", [{"mcp": []}, {"mcp": {"x": -1}}, {"mcp": {"x": True}}, {"mcp": {"x": "1"}},
                                 {"mcp": {f"s{i}": 1 for i in range(65)}}])
def test_clean_sample_rejects_bad_mcp(bad):
    with pytest.raises(ValidationError):
        transcripts.clean_sample({"agent": "a1", **bad})


def test_clean_sample_cleans_mcp_names():
    got = transcripts.clean_sample({"agent": "a1", "mcp": {"a\x1bb": 2}})
    assert got["mcp"] == {"ab": 2}


def _rec(harness, name, enabled=True):
    return {"harness": harness, "scope": "user", "source": "~/x", "name": name, "transport": "stdio",
            "command": "c", "urlHost": None, "enabled": enabled}


def test_tc_mcp07_agents_configured_and_used(tmp_path):
    store = Store(tmp_path)
    commands.init_project(store, "P", force=True, now=NOW)
    commands.register_host(store, {"id": "box", "kind": "metal", "arch": "x86_64", "os": "linux",
                                   "mcp": [_rec("claude", "zeta"), _rec("claude", "alpha"), _rec("claude", "off", False),
                                           _rec("cursor", "curs"), _rec("claude", "alpha")]},
                           remote=False, via="local", now=NOW)
    commands.record_event(store, "c1", "start", 0, "", now=NOW, host="box", harness="claude")
    commands.record_event(store, "u1", "start", 0, "", now=NOW, host="box", harness="cursor")
    commands.record_event(store, "n1", "start", 0, "", now=NOW, host="box")
    commands.record_event(store, "g1", "start", 0, "", now=NOW, host="box", harness="grok")
    commands.record_event(store, "x1", "start", 0, "", now=NOW, harness="claude")
    store.write_tokens({"agent": "n1", "input": 1, "cacheRead": 0, "output": 1, "mcp": {"codegraph": 9},
                        "source": "transcript", "t": "2026-12-02T15:00:00.000Z"})
    snap = commands.snapshot(store, now=NOW)
    ag = {a["id"]: a for a in snap["agents"]}
    assert ag["c1"]["mcp"] == {"configured": ["alpha", "zeta"], "used": {}}
    assert ag["u1"]["mcp"] == {"configured": ["curs"], "used": {}}
    assert ag["n1"]["mcp"] == {"configured": [], "used": {"codegraph": 9}}
    assert "mcp" not in ag["g1"] and "mcp" not in ag["x1"]
    assert ag["c1"]["harness"] == "claude" and ag["n1"]["harness"] is None
    assert len(snap["hosts"][0]["mcp"]) == 5  # duplicates are kept as given; records are not merged
    assert mcp.usage_line(ag["n1"]["mcp"]) == "mcp: codegraph(9)"
    assert mcp.usage_line({"configured": ["b", "a"], "used": {"z": 2}}) == "mcp: z(2), b, a"
    assert mcp.usage_line(None) == ""


def test_hosts_without_mcp_default_empty(tmp_path):
    store = Store(tmp_path)
    commands.register_host(store, {"id": "plain", "kind": "metal"}, remote=False, via="local", now=NOW)
    snap = commands.snapshot(store, now=NOW)
    assert snap["hosts"][0]["mcp"] == []
    assert model.tree_lines(model.topology(snap)) == ["plain metal unknown other"]


def test_tree_lines_show_mcp_count(tmp_path):
    store = Store(tmp_path)
    commands.register_host(store, {"id": "h", "kind": "metal", "mcp": [_rec("claude", "a"), _rec("pi", "b")]},
                           remote=False, via="local", now=NOW)
    snap = commands.snapshot(store, now=NOW)
    assert model.tree_lines(model.topology(snap))[0].endswith("mcp:2")


def test_validate_host_record_filters_mcp():
    from metatrack.hosts import validate_host_record

    good = {**_rec("claude", "ok"), "args": ["SECRET"], "env": {"K": "SECRET"}, "extra": 1}
    recs = [good, "str", {**_rec("nobody", "x")}, {**_rec("claude", "")}, {**_rec("claude", "n"), "source": "/abs/p"},
            {**_rec("claude", "n"), "transport": "ws"}, {**_rec("claude", "n"), "enabled": "yes"}]
    out = validate_host_record({"id": "h", "mcp": recs})["mcp"]
    assert out == [_rec("claude", "ok")]
    big = validate_host_record({"id": "h", "mcp": [_rec("claude", f"s{i}") for i in range(2000)]})
    assert len(big["mcp"]) == 1024
    assert validate_host_record({"id": "h", "mcp": "junk"})["mcp"] == []


def test_event_harness_validation(tmp_path):
    store = Store(tmp_path)
    with pytest.raises(ValidationError) as ei:
        commands.record_event(store, "a", "start", 0, "", now=NOW, harness="bogus")
    assert ei.value.code == "bad_harness"
    assert store.read_events("a") == []
    assert commands.local_harness(None, {"CLAUDECODE": "1"}) == "claude"
    assert commands.local_harness(None, {"CLAUDECODE": "1", "TRACKER_HARNESS": "grok"}) == "grok"
    assert commands.local_harness("cursor", {"TRACKER_HARNESS": "grok"}) == "cursor"
    assert commands.local_harness(None, {}) is None
