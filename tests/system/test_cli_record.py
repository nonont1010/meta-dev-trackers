"""meta-track record / recordings."""

import json
import os
import subprocess
import sys

PYTHON = os.environ.get("PYTHON", sys.executable)
T0 = "2026-12-05T10:00:00.000Z"
T1 = "2026-12-05T10:02:00.000Z"


def _run(root, *argv, now=T0):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")]),
           "TRACKER_NOW": now}
    return subprocess.run([PYTHON, "-m", "metatrack", "--root", str(root), *argv],
                          env=env, capture_output=True, text=True, timeout=60)


def test_config_round_trip(tmp_path):
    assert _run(tmp_path, "init", "P").returncode == 0
    r = _run(tmp_path, "record", "config", "--max-hours", "2", "--max-mb", "100", "--total-gb", "1.5",
             "--audio", "off", "--bitrate", "16000", "--chunk-sec", "5", "--states", "on",
             "--state-every", "30", "--shots", "on", "--shot-every", "20", "--shot-width", "800",
             "--shot-quality", "0.5", "--shot-max-kb", "512")
    assert r.returncode == 0, r.stderr
    got = json.loads((tmp_path / ".tracker" / "recording.json").read_text())
    assert got["maxDurationSec"] == 7200 and got["maxBytes"] == 100 * 1048576
    assert got["maxTotalBytes"] == int(1.5 * 1073741824) and got["audio"] is False
    assert got["audioBitrate"] == 16000 and got["shotMaxBytes"] == 524288 and got["shotQuality"] == 0.5
    assert "audio false" in _run(tmp_path, "record", "config").stdout
    assert _run(tmp_path, "record", "config", "--reset").returncode == 0
    assert not (tmp_path / ".tracker" / "recording.json").exists()


def test_bad_config(tmp_path):
    for argv in (["--max-hours", "0"], ["--audio", "maybe"], ["--bitrate", "x"], ["--chunk-sec", "1.5"]):
        r = _run(tmp_path, "record", "config", *argv)
        assert r.returncode != 0 and "bad_config" in r.stderr, argv
    assert not (tmp_path / ".tracker" / "recording.json").exists()


def test_start_tick_stop_list_rm(tmp_path):
    assert _run(tmp_path, "init", "P").returncode == 0
    assert _run(tmp_path, "record", "status").stdout.strip() == "not recording"
    r = _run(tmp_path, "--json", "record", "start", "--label", "demo")
    assert r.returncode == 0, r.stderr
    rid = json.loads(r.stdout)["recording"]["id"]
    assert _run(tmp_path, "record", "start").returncode != 0
    assert rid in _run(tmp_path, "record", "status", now=T1).stdout
    r = _run(tmp_path, "record", "tick", now=T1)
    assert r.returncode == 0 and "states=" in r.stdout, r.stderr
    assert (tmp_path / ".tracker" / "recordings" / rid / "states.jsonl").read_text().strip()
    r = _run(tmp_path, "record", "stop", now=T1)
    assert r.returncode == 0 and "user" in r.stdout
    out = _run(tmp_path, "recordings", now=T1).stdout.splitlines()
    assert out[0].startswith(rid) and "user" in out[0] and "states=" in out[0]
    assert out[-1].startswith("total ")
    assert json.loads(_run(tmp_path, "--json", "recordings").stdout)["recordings"][0]["id"] == rid
    assert _run(tmp_path, "recordings", "rm", rid).stdout == f"{rid} removed\n"
    assert not (tmp_path / ".tracker" / "recordings" / rid).exists()
    r = _run(tmp_path, "recordings", "rm", rid)
    assert r.returncode != 0 and "unknown_recording" in r.stderr
