"""Static checks for the studio recording code in the dashboard."""
import re
import shutil
import subprocess
from pathlib import Path

RES = Path(__file__).resolve().parents[2] / "src" / "metatrack" / "resources"


def test_studio_js_records_audio_and_shots():
    script = (RES / "studio.js").read_text(encoding="utf-8")
    for needle in ("createMediaStreamDestination", "MediaRecorder", "getDisplayMedia"):
        assert needle in script
    for path in ("/api/recordings/start", "/api/recordings/stop", "/audio", "/shot", "/api/recordings/config"):
        assert path in script
    assert "recorder:" in script


def test_index_html_has_record_ui_without_innerhtml():
    page = (RES / "index.html").read_text(encoding="utf-8")
    assert 'id="rec-toggle"' in page
    assert "/api/recordings" in page
    assert "Export MP4" in page
    assert "/mp4" in page
    assert not re.search(r"innerHTML\s*=", page)
    assert not re.search(r"innerHTML\s*=", (RES / "studio.js").read_text(encoding="utf-8"))


def test_studio_js_parses_when_node_exists():
    node = shutil.which("node")
    if not node:
        return
    done = subprocess.run([node, "--check", str(RES / "studio.js")], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_recorder_is_wired_after_studio_js_loads():
    # studio.js is loaded after the inline script, so code that reads
    # window.metatrackStudio while the page parses sees nothing and never wires
    # the Record button. Such code must wait for DOMContentLoaded.
    page = (RES / "index.html").read_text(encoding="utf-8")
    inline_end = page.index('<script src="/studio.js">')
    inline = page[:inline_end]
    wiring = inline.index('getElementById("rec-toggle").addEventListener')
    block_start = inline.rfind("\n", 0, inline.rfind("var S = window.metatrackStudio", 0, wiring))
    opener = inline[inline.rfind("\n", 0, block_start - 1) + 1:block_start]
    assert "DOMContentLoaded" in opener, opener
    assert not re.search(r"^\(function \(\) \{\s*\n\s*var S = window\.metatrackStudio", inline, re.M)
