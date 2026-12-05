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
    assert not re.search(r"innerHTML\s*=", page)
    assert not re.search(r"innerHTML\s*=", (RES / "studio.js").read_text(encoding="utf-8"))


def test_studio_js_parses_when_node_exists():
    node = shutil.which("node")
    if not node:
        return
    done = subprocess.run([node, "--check", str(RES / "studio.js")], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
