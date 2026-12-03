import json
import os
import subprocess
import sys
from pathlib import Path


def _env(extra=None):
    base = {**os.environ, "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")])}
    if extra:
        base.update(extra)
    return base


def _run(args, *, root: Path | None = None, env=None):
    python = os.environ.get("PYTHON", sys.executable)
    cmd = [python, "-m", "metatrack"]
    if root is not None:
        cmd.extend(["--root", str(root)])
    cmd.extend(args)
    return subprocess.run(cmd, env=_env(env), capture_output=True, text=True)


def test_event_bad_id_stderr(tmp_path):
    result = _run(["event", "../x", "start", "0", "hi"], root=tmp_path)
    assert result.returncode == 1
    assert "meta-track: bad_id:" in result.stderr


def test_tc_s01_serve_default_host():
    from metatrack.cli import parse_serve_bind

    host, port = parse_serve_bind([])
    assert host == "127.0.0.1"
    assert port == 4780
    host2, _ = parse_serve_bind(["--host", "0.0.0.0"])
    assert host2 == "0.0.0.0"


def test_tc_c01_show_after_import_and_set_done(tmp_path):
    tasks_file = tmp_path / "tasks.json"
    tasks_file.write_text(json.dumps([{"id": "t1", "title": "Task One"}]))
    fixed = {"TRACKER_NOW": "2026-12-02T15:00:00.000Z"}
    assert _run(["import-tasks", str(tasks_file)], root=tmp_path, env=fixed).returncode == 0
    assert _run(["set", "t1", "done"], root=tmp_path, env=fixed).returncode == 0
    show = _run(["show"], root=tmp_path, env=fixed)
    assert show.returncode == 0
    assert any(line.startswith("t1 done ") for line in show.stdout.splitlines())


def test_tc_c02_compat_init_and_check_aliases(tmp_path):
    fixed = {"TRACKER_NOW": "2026-12-02T15:00:00.000Z"}
    init = _run(["--init", "Demo"], root=tmp_path, env=fixed)
    assert init.returncode == 0
    assert (tmp_path / ".tracker" / "plan.json").is_file()

    check = _run(["--check", "unit-core", "pass", "ok"], root=tmp_path, env=fixed)
    assert check.returncode == 0
    assert (tmp_path / ".tracker" / "checks" / "unit-core.json").is_file()