"""TC-MCP11. 8 harnesses x 256 servers discover in under 200 ms."""

import json
import time

from metatrack import mcp


def test_tc_mcp11_discover_is_fast(tmp_path):
    home, root = tmp_path / "home", tmp_path / "proj"
    home.mkdir()
    root.mkdir()
    servers = {f"s{i:03}": {"command": f"/bin/s{i}", "args": ["x"] * 4, "env": {"A": "b"}} for i in range(256)}
    toml = "".join(f'[mcp_servers.s{i:03}]\ncommand = "/bin/s{i}"\nargs = ["x"]\n' for i in range(256))

    def put(rel, text):
        p = home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    put(".claude.json", json.dumps({"mcpServers": servers}))
    put(".gemini/antigravity/mcp_config.json", json.dumps({"mcpServers": servers}))
    put(".gemini/settings.json", json.dumps({"mcpServers": servers}))
    put(".cursor/mcp.json", json.dumps({"mcpServers": servers}))
    put(".codex/config.toml", toml)
    put(".grok/config.toml", toml)
    put(".pi/agent/mcp.json", json.dumps({"mcpServers": servers}))
    put(".config/opencode/opencode.jsonc", "// c\n" + json.dumps({"mcp": {
        k: {"type": "local", "command": ["/bin/x"]} for k in servers}}).replace("}}", "},}"))
    env = {"TRACKER_MCP_HOME": str(home), "HOME": str(home)}
    mcp.discover(root, environ=env)  # warm the import and file caches
    t0 = time.perf_counter()
    got = mcp.discover(root, environ=env)
    elapsed = time.perf_counter() - t0
    assert len(got["servers"]) == 1024  # the 1024 total cap applies
    assert elapsed < 0.2, f"discover took {elapsed * 1000:.0f} ms"
