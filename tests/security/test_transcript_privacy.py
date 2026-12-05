"""TC-TX06. Text from a transcript never reaches the tokens file, the snapshot,
CLI output, or /api/state. Counts, model and time only."""

import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

from metatrack import web
from metatrack.store import Store

PYTHON = os.environ.get("PYTHON", sys.executable)
FIX = Path(__file__).resolve().parents[1] / "fixtures" / "transcripts"
CANARY = "SECRET-CANARY"


def test_tc_tx06_canary_stays_in_the_transcript(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    claude = tmp_path / "claude"
    agy = tmp_path / "agy"
    (claude / "projects" / "-w").mkdir(parents=True)
    shutil.copy(FIX / "claude" / "basic.jsonl", claude / "projects" / "-w" / "c1.jsonl")
    logs = agy / "brain" / "a1" / ".system_generated" / "logs"
    logs.mkdir(parents=True)
    shutil.copy(FIX / "agy" / "basic.jsonl", logs / "transcript.jsonl")
    assert CANARY in (logs / "transcript.jsonl").read_text()

    env = {**os.environ, "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")]),
           "TRACKER_NOW": "2026-12-04T00:00:00.000Z", "TRACKER_CLAUDE_HOMES": str(claude),
           "TRACKER_AGY_HOME": str(agy)}

    def run(*argv):
        r = subprocess.run([PYTHON, "-m", "metatrack", "--root", str(root), *argv],
                           env=env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        return r.stdout + r.stderr

    run("init", "P")
    plan = json.loads((root / ".tracker" / "plan.json").read_text())
    plan["agents"] = [{"id": "api"}, {"id": "web"}]
    (root / ".tracker" / "plan.json").write_text(json.dumps(plan))
    out = run("link", "api", "--harness", "claude", "--session", "c1")
    out += run("link", "web", "--harness", "antigravity", "--session", "a1")
    out += run("scrape") + run("--json", "scrape") + run("--json", "show") + run("show")
    out += run("sessions") + run("--json", "sessions")

    written = sorted((root / ".tracker" / "tokens").glob("*.json"))
    assert [p.stem for p in written] == ["api", "web"]
    for path in (root / ".tracker").rglob("*"):
        if path.is_file():
            assert CANARY not in path.read_text(errors="replace"), path
    assert CANARY not in out

    port = web.serve(Store(root), "127.0.0.1", 0)
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=5) as resp:
        state = resp.read().decode()
    assert '"source": "transcript"' in state or '"source":"transcript"' in state
    assert CANARY not in state
