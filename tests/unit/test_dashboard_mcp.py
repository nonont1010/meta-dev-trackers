"""Static checks for the MCP display in the dashboard (TC-MCP10)."""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

RES = Path(__file__).resolve().parents[2] / "src" / "metatrack" / "resources"


def _page():
    return (RES / "index.html").read_text(encoding="utf-8")


def test_dashboard_renders_mcp_as_text():
    page = _page()
    assert ".mcp" in page
    assert "mcpChips" in page and "mcpHostList" in page
    assert not re.search(r"innerHTML\s*=", page)
    assert not re.search(r"insertAdjacentHTML|document\.write", page)
    for fn in ("mcpChips", "mcpHostList"):
        start = page.index("function " + fn)
        body = page[start:page.index("\nfunction ", start + 1)]
        assert "textContent" in body or fn == "mcpChips"
    chips_use = page.index("mcpChips(a.mcp)")
    assert "textContent = m.text" in page[chips_use:chips_use + 300]


def test_inline_script_parses_when_node_exists():
    node = shutil.which("node")
    if not node:
        return
    page = _page()
    blocks = re.findall(r"<script>(.*?)</script>", page, re.S)
    assert blocks
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "inline.js"
        path.write_text("\n".join(blocks), encoding="utf-8")
        done = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
