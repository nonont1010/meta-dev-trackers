"""Cross-surface parity: TC-H10, TC-S02, TC-P01, TC-P03.

Every scenario here runs the same logical command through two (or more)
surfaces on a *fresh* temp root per surface, with `TRACKER_NOW` pinned so
hashes never flake on the wall clock. CLI runs as a real subprocess
(`python -m metatrack`); the web surface runs in-process via
`metatrack.web.serve` on an ephemeral port, same pattern as
`tests/system/test_web.py`. TUI/GUI are exercised through the pure
`frame`/`layout` functions plus one withdrawn Tk window, same pattern as
`tests/unit/test_tui_frame.py` and `tests/unit/test_gui_layout.py`.

`serve`, SSE, and full event history are out of scope here (surface
exclusion table in `contracts/api.md`). Studio/book/sidekick (Wave D,
`08-studio-book-sidekick.md`) are not tested.
"""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from metatrack import commands, gui, tui
from metatrack import web as metatrack_web
from metatrack.bindings import BINDINGS
from metatrack.model import parse_time
from metatrack.store import Store

FIXED_NOW = "2026-12-02T15:00:00.000Z"
NOW = parse_time(FIXED_NOW)

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"
SWARM_FIXTURE = FIXTURES_DIR / "SWARM.md"

PYTHON = os.environ.get("PYTHON", sys.executable)


# --- small CLI/web helpers -------------------------------------------------


# The CLI stamps this machine's id on events (Wave F); HTTP takes it in the body.
HOST = "parity-host"


def _cli_env():
    base = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "TRACKER_HARNESS")}
    return {
        **base,
        "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")]),
        "TRACKER_NOW": FIXED_NOW,
        "TRACKER_HOST": HOST,
    }


def _run_cli(root: Path, args: list[str]) -> dict:
    cmd = [PYTHON, "-m", "metatrack", "--root", str(root), "--json", *args]
    result = subprocess.run(cmd, env=_cli_env(), capture_output=True, text=True)
    assert result.returncode == 0, (
        f"cli {args} failed rc={result.returncode} stdout={result.stdout!r} stderr={result.stderr!r}"
    )
    return json.loads(result.stdout)


def _start_server(root: Path) -> tuple[Store, int]:
    store = Store(root)
    port = metatrack_web.serve(store, "127.0.0.1", 0)
    return store, port


def _post_json(port: int, path: str, payload: object) -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        body = json.dumps(payload).encode("utf-8")
        conn.request(
            "POST",
            path,
            body=body,
            headers={"Content-Type": "application/json", "Content-Length": str(len(body))},
        )
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read())
    finally:
        conn.close()


def _get_json(port: int, path: str) -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read())
    finally:
        conn.close()


# --- TC-H10: one `event`, CLI --json snapshotHash == GET /api/state hash --


def test_tc_h10_cli_event_hash_equals_http_state_hash(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACKER_NOW", FIXED_NOW)
    cli_root = tmp_path / "cli"
    http_root = tmp_path / "http"
    cli_root.mkdir()
    http_root.mkdir()

    cli_result = _run_cli(cli_root, ["event", "api", "start", "10", "hello", "world"])
    assert "snapshotHash" in cli_result

    store, port = _start_server(http_root)
    status, http_result = _post_json(
        port, "/api/event", {"agent": "api", "state": "start", "pct": 10, "msg": "hello world", "host": HOST}
    )
    assert status == 200
    assert http_result["snapshotHash"] == cli_result["snapshotHash"]

    status, state = _get_json(port, "/api/state")
    assert status == 200
    assert state["hash"] == cli_result["snapshotHash"]


# --- TC-S02: id `../x` on CLI and POST /api/event: same code, no escape --


def test_tc_s02_bad_agent_id_same_code_both_surfaces_no_escape(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACKER_NOW", FIXED_NOW)
    cli_root = tmp_path / "cli"
    http_root = tmp_path / "http"
    cli_root.mkdir()
    http_root.mkdir()

    cli_proc = subprocess.run(
        [PYTHON, "-m", "metatrack", "--root", str(cli_root), "--json", "event", "../x", "start", "0", "hi"],
        env=_cli_env(),
        capture_output=True,
        text=True,
    )
    assert cli_proc.returncode == 1
    assert "meta-track: bad_id:" in cli_proc.stderr

    store, port = _start_server(http_root)
    status, body = _post_json(port, "/api/event", {"agent": "../x", "state": "start", "pct": 0, "msg": "hi"})
    assert status == 400
    assert body["ok"] is False
    assert body["error"]["code"] == "bad_id"

    # Neither surface created anything outside .tracker/events. validate_id
    # raises before any file I/O, so a fresh root should still have no
    # .tracker directory at all; in particular no "x.jsonl" escaping one
    # level above events/.
    for root in (cli_root, http_root):
        assert not (root / ".tracker").exists()
        assert not list(root.rglob("x.jsonl"))
    assert not list(tmp_path.rglob("x.jsonl"))


# --- TC-P01: parity table -------------------------------------------------
#
# Parity command ids per plan.md section 6: init, event, set, check, phase,
# tokens, import_tasks, manifest, app. CLI word `plan` is command id
# `manifest`. Web POST /api/plan sends manifest text, not a path. `set`
# requires the id to already be in the plan (import first).


def _cli_init(root: Path) -> dict:
    return _run_cli(root, ["init", "Demo Project"])


def _http_init(port: int) -> dict:
    status, body = _post_json(port, "/api/init", {"name": "Demo Project"})
    assert status == 200
    return body


def _cli_event(root: Path) -> dict:
    return _run_cli(root, ["event", "api", "start", "10", "hello", "world"])


def _http_event(port: int) -> dict:
    status, body = _post_json(port, "/api/event", {"agent": "api", "state": "start", "pct": 10, "msg": "hello world", "host": HOST})
    assert status == 200
    return body


def _cli_set(root: Path) -> dict:
    tasks_path = root / "tasks.json"
    tasks_path.write_text(json.dumps([{"id": "t1", "title": "Task One"}]), encoding="utf-8")
    _run_cli(root, ["import-tasks", str(tasks_path)])
    return _run_cli(root, ["set", "t1", "running", "go"])


def _http_set(port: int) -> dict:
    status, body = _post_json(port, "/api/import-tasks", [{"id": "t1", "title": "Task One"}])
    assert status == 200
    status, body = _post_json(port, "/api/set", {"id": "t1", "state": "running", "note": "go", "host": HOST})
    assert status == 200
    return body


def _cli_check(root: Path) -> dict:
    return _run_cli(root, ["check", "unit-core", "pass", "212", "tests"])


def _http_check(port: int) -> dict:
    status, body = _post_json(port, "/api/check", {"name": "unit-core", "status": "pass", "detail": "212 tests"})
    assert status == 200
    return body


def _cli_phase(root: Path) -> dict:
    _run_cli(root, ["plan", "--manifest", str(SWARM_FIXTURE)])
    return _run_cli(root, ["phase", "p1", "active"])


def _http_phase(port: int) -> dict:
    text = SWARM_FIXTURE.read_text(encoding="utf-8")
    status, body = _post_json(port, "/api/plan", {"manifest": text})
    assert status == 200
    status, body = _post_json(port, "/api/phase", {"id": "p1", "status": "active"})
    assert status == 200
    return body


def _cli_tokens(root: Path) -> dict:
    return _run_cli(root, ["tokens", "api", "1000", "200", "500", "1200", "sonnet"])


def _http_tokens(port: int) -> dict:
    status, body = _post_json(
        port,
        "/api/tokens",
        {"agent": "api", "input": 1000, "cacheRead": 200, "output": 500, "contextUsed": 1200, "model": "sonnet"},
    )
    assert status == 200
    return body


def _cli_import_tasks(root: Path) -> dict:
    tasks_path = root / "tasks.json"
    tasks_path.write_text(
        json.dumps([{"id": "t1", "title": "Task One"}, {"id": "t2", "title": "Task Two"}]), encoding="utf-8"
    )
    return _run_cli(root, ["import-tasks", str(tasks_path)])


def _http_import_tasks(port: int) -> dict:
    status, body = _post_json(
        port, "/api/import-tasks", [{"id": "t1", "title": "Task One"}, {"id": "t2", "title": "Task Two"}]
    )
    assert status == 200
    return body


def _cli_manifest(root: Path) -> dict:
    return _run_cli(root, ["plan", "--manifest", str(SWARM_FIXTURE)])


def _http_manifest(port: int) -> dict:
    text = SWARM_FIXTURE.read_text(encoding="utf-8")
    status, body = _post_json(port, "/api/plan", {"manifest": text})
    assert status == 200
    return body


def _cli_app(root: Path) -> dict:
    return _run_cli(root, ["app", "https://example.test", "My", "App"])


def _http_app(port: int) -> dict:
    status, body = _post_json(port, "/api/app", {"url": "https://example.test", "label": "My App"})
    assert status == 200
    return body


PARITY_COMMANDS = [
    ("init", _cli_init, _http_init),
    ("event", _cli_event, _http_event),
    ("set", _cli_set, _http_set),
    ("check", _cli_check, _http_check),
    ("phase", _cli_phase, _http_phase),
    ("tokens", _cli_tokens, _http_tokens),
    ("import_tasks", _cli_import_tasks, _http_import_tasks),
    ("manifest", _cli_manifest, _http_manifest),
    ("app", _cli_app, _http_app),
]


@pytest.mark.parametrize(
    "command_id, cli_fn, http_fn", PARITY_COMMANDS, ids=[c[0] for c in PARITY_COMMANDS]
)
def test_tc_p01_cli_hash_equals_http_hash_and_tui_gui_agree(
    tmp_path, monkeypatch, command_id, cli_fn, http_fn
):
    monkeypatch.setenv("TRACKER_NOW", FIXED_NOW)
    cli_root = tmp_path / "cli"
    http_root = tmp_path / "http"
    cli_root.mkdir()
    http_root.mkdir()

    cli_result = cli_fn(cli_root)
    store, port = _start_server(http_root)
    http_result = http_fn(port)

    assert "snapshotHash" in cli_result, command_id
    assert "snapshotHash" in http_result, command_id
    assert cli_result["snapshotHash"] == http_result["snapshotHash"], (
        f"{command_id}: cli snapshotHash {cli_result['snapshotHash']!r} != "
        f"http snapshotHash {http_result['snapshotHash']!r}"
    )

    status, state = _get_json(port, "/api/state")
    assert status == 200
    assert state["hash"] == http_result["snapshotHash"], command_id

    # TUI frame and GUI layout, built from each surface's own on-disk
    # state, must agree on which agent ids exist.
    snap_cli = commands.snapshot(Store(cli_root), now=NOW)
    snap_http = commands.snapshot(Store(http_root), now=NOW)
    ids_cli = {a["id"] for a in snap_cli["agents"]}
    ids_http = {a["id"] for a in snap_http["agents"]}
    assert ids_cli == ids_http, command_id

    frame_text = tui.frame(snap_cli, selected=0, help_open=False)
    for aid in ids_cli:
        assert aid in frame_text, (command_id, aid)

    layout_spec = gui.layout(snap_http)
    assert {row["id"] for row in layout_spec["rows"]} == ids_http, command_id


# --- TC-P03: TUI help lists every key; GUI widgets == button+accel names --


def test_tc_p03_tui_help_has_every_key_and_gui_widgets_match_bindings(tmp_path):
    snap = {"project": "Demo", "agents": []}
    help_text = tui.frame(snap, selected=0, help_open=True)
    for entry in BINDINGS.values():
        for key in entry["tui"]:
            assert key in help_text

    expected = {
        entry["gui"]["name"] for entry in BINDINGS.values() if entry["gui"]["kind"] in ("button", "accel")
    }

    store = Store(tmp_path)
    root = gui.build_window(store)
    root.withdraw()
    try:
        names = gui.widget_commands(root)
        assert names == expected
    finally:
        root.destroy()
