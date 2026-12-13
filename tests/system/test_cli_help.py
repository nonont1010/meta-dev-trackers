"""`<command> --help` prints help and does nothing; the source launcher works in the caller's folder."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

PYTHON = os.environ.get("PYTHON", sys.executable)
LAUNCHER = Path(__file__).resolve().parents[2] / "bin" / "meta-track"


def _launch(cwd, *argv):
    env = {k: v for k, v in os.environ.items() if k not in ("TRACKER_ROOT", "TRACKER_URL", "PYTHONPATH")}
    return subprocess.run([str(LAUNCHER), *argv], cwd=cwd, env={**env, "PYTHON": PYTHON},
                          capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("argv", [
    ("init", "--help"), ("init", "-h"), ("init", "--force", "--help"), ("serve", "--help"),
    ("serve", "--port", "0", "-h"), ("tui", "--help"), ("gui", "--help"), ("record", "start", "--help"),
    ("set", "--help"), ("set", "T1", "-h"), ("event", "--help"), ("api", "--help"),
    ("feedback", "add", "--help"), ("--url", "http://127.0.0.1:1", "show", "--help"),
])
def test_help_after_a_command_prints_help_and_writes_nothing(tmp_path, argv):
    r = _launch(tmp_path, *argv)
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("usage: meta-track")
    assert list(tmp_path.iterdir()) == []


def test_help_word_inside_a_message_is_still_recorded(tmp_path):
    r = _launch(tmp_path, "api", "progress", "40", "ran", "cmd", "--help")
    assert r.returncode == 0, r.stderr
    assert not r.stdout.startswith("usage:")
    assert "--help" in (tmp_path / ".tracker/events/api.jsonl").read_text()


def test_launcher_uses_the_callers_folder_and_imports_nothing_from_it(tmp_path):
    (tmp_path / "metatrack").mkdir()
    (tmp_path / "metatrack/__init__.py").write_text("raise SystemExit(97)")
    (tmp_path / "json.py").write_text("raise SystemExit(98)")
    r = _launch(tmp_path, "init", "Demo")
    assert r.returncode == 0, r.stderr
    assert json.loads((tmp_path / ".tracker/plan.json").read_text())["project"] == "Demo"
