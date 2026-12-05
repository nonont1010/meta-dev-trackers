"""TC-REC10: CLI and HTTP recording commands give the same config file and
the same snapshot hash (spec/06-recording)."""

from __future__ import annotations

import json

from test_surface_parity import FIXED_NOW, _get_json, _post_json, _run_cli, _start_server


def test_tc_rec10_config_file_matches(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACKER_NOW", FIXED_NOW)
    cli_root, http_root = tmp_path / "cli", tmp_path / "http"
    cli_root.mkdir()
    http_root.mkdir()

    _run_cli(cli_root, ["record", "config", "--max-hours", "2", "--max-mb", "64",
                        "--shots", "on", "--shot-every", "30"])
    _, port = _start_server(http_root)
    status, body = _post_json(port, "/api/recordings/config", {
        "maxDurationSec": 7200, "maxBytes": 64 * 1024 * 1024, "shots": True, "shotEverySec": 30,
    })
    assert status == 200, body

    cli_cfg = json.loads((cli_root / ".tracker" / "recording.json").read_text())
    http_cfg = json.loads((http_root / ".tracker" / "recording.json").read_text())
    assert cli_cfg == http_cfg == {
        "maxDurationSec": 7200, "maxBytes": 64 * 1024 * 1024, "shots": True, "shotEverySec": 30,
    }
    status, got = _get_json(port, "/api/recordings/config")
    assert status == 200 and got["config"]["maxDurationSec"] == 7200


def test_tc_rec10_start_and_stop_hash_matches(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACKER_NOW", FIXED_NOW)
    cli_root, http_root = tmp_path / "cli", tmp_path / "http"
    cli_root.mkdir()
    http_root.mkdir()
    _, port = _start_server(http_root)

    cli_start = _run_cli(cli_root, ["record", "start", "--label", "demo"])
    status, http_start = _post_json(port, "/api/recordings/start", {"label": "demo"})
    assert status == 200, http_start
    assert cli_start["recording"]["id"] == http_start["recording"]["id"]
    assert cli_start["snapshotHash"] == http_start["snapshotHash"]
    _, state = _get_json(port, "/api/state")
    assert state["hash"] == http_start["snapshotHash"]
    assert state["studio"]["recording"] == {"active": http_start["recording"]["id"], "count": 1}

    cli_stop = _run_cli(cli_root, ["record", "stop"])
    status, http_stop = _post_json(port, "/api/recordings/stop", {})
    assert status == 200, http_stop
    assert cli_stop["snapshotHash"] == http_stop["snapshotHash"]
    assert cli_stop["snapshotHash"] != cli_start["snapshotHash"]
