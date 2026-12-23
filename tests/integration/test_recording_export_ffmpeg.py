"""Integration tests for real ffmpeg MP4 export across core, HTTP, and CLI."""

from __future__ import annotations

import http.client
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from metatrack import commands, recording, web
from metatrack.store import Store

PYTHON = os.environ.get("PYTHON", sys.executable)
T0 = datetime(2026, 12, 5, 11, 0, 0, tzinfo=timezone.utc)


def at(sec: int) -> datetime:
    return T0 + timedelta(seconds=sec)


def _require_tools() -> tuple[str, str]:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    assert ffmpeg, "ffmpeg is required on PATH"
    assert ffprobe, "ffprobe is required on PATH"
    return ffmpeg, ffprobe


def _make_jpeg(tmp_path: Path, color: str, name: str) -> bytes:
    ffmpeg, _ = _require_tools()
    out = tmp_path / name
    proc = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=640x360:d=1",
            "-frames:v",
            "1",
            str(out),
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    assert proc.returncode == 0
    return out.read_bytes()


def _make_webm_audio_chunks(tmp_path: Path) -> list[bytes]:
    ffmpeg, _ = _require_tools()
    out = tmp_path / "tone.webm"
    proc = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            "-c:a",
            "libopus",
            str(out),
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    assert proc.returncode == 0
    data = out.read_bytes()
    mid = len(data) // 2
    return [data[:mid], data[mid:]]


def _probe_mp4(path: Path, *, expect_audio: bool) -> None:
    _, ffprobe = _require_tools()
    raw = path.read_bytes()
    assert len(raw) > 16 and raw[4:8] == b"ftyp"
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,width,height",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    streams = json.loads(proc.stdout)["streams"]
    video = [s for s in streams if s["codec_type"] == "video"]
    audio = [s for s in streams if s["codec_type"] == "audio"]
    assert len(video) == 1
    assert video[0]["codec_name"] == "h264"
    assert video[0]["width"] == 1280 and video[0]["height"] == 720
    if expect_audio:
        assert len(audio) == 1 and audio[0]["codec_name"] == "aac"
    else:
        assert audio == []


def _http_get(port: int, path: str):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
    finally:
        conn.close()


def _run_cli(args: list[str], *, cwd: Path | None = None):
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(Path("src").resolve()), os.environ.get("PYTHONPATH", "")]),
        "TRACKER_NOW": "2026-12-05T11:00:00.000Z",
    }
    return subprocess.run(
        [PYTHON, "-m", "metatrack", *args],
        env=env,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=60,
    )


def _init_with_state(tmp_path: Path) -> tuple[Store, str]:
    store = Store(tmp_path)
    commands.init_project(store, "ExportDemo", force=True, now=T0)
    commands.record_event(store, "api", "start", 25, "building exporter", now=T0)
    commands.record_check(store, "unit", "pass", "ok", now=T0)
    rid = recording.start(store, label="states-demo", now=T0)["recording"]["id"]
    snap1 = commands.snapshot(store, now=T0)
    recording.append_state(store, rid, snap1, now=T0)
    commands.record_event(store, "api", "done", 100, "finished", now=at(2))
    snap2 = commands.snapshot(store, now=at(2))
    recording.append_state(store, rid, snap2, now=at(2))
    return store, rid


def test_export_states_real_ffmpeg(tmp_path):
    store, rid = _init_with_state(tmp_path / "proj")
    recording.stop(store, rid, now=at(4))
    out = tmp_path / "states.mp4"
    res = commands.record_export(store, rid, out)
    assert res["source"] == "states" and res["frames"] == 2 and res["hasAudio"] is False
    _probe_mp4(out, expect_audio=False)


def test_export_shots_real_ffmpeg(tmp_path):
    store = Store(tmp_path / "proj")
    commands.init_project(store, "ShotDemo", force=True, now=T0)
    rid = recording.start(store, label="shots-demo", now=T0)["recording"]["id"]
    j1 = _make_jpeg(tmp_path, "navy", "s1.jpg")
    j2 = _make_jpeg(tmp_path, "teal", "s2.jpg")
    recording.append_shot(store, rid, j1, "image/jpeg", now=T0)
    recording.append_shot(store, rid, j2, "image/jpeg", now=at(60))
    recording.stop(store, rid, now=at(62))
    out = tmp_path / "shots.mp4"
    res = commands.record_export(store, rid, out, source="shots")
    assert res["source"] == "shots" and res["frames"] == 2 and res["hasAudio"] is False
    _probe_mp4(out, expect_audio=False)


def test_export_states_with_audio_real_ffmpeg(tmp_path):
    store, rid = _init_with_state(tmp_path / "proj")
    for idx, chunk in enumerate(_make_webm_audio_chunks(tmp_path)):
        recording.append_audio(store, rid, chunk, "audio/webm", now=at(idx))
    recording.stop(store, rid, now=at(4))
    out = tmp_path / "states-audio.mp4"
    res = commands.record_export(store, rid, out)
    assert res["source"] == "states" and res["frames"] == 2 and res["hasAudio"] is True
    _probe_mp4(out, expect_audio=True)


def test_export_audio_only_title_real_ffmpeg(tmp_path):
    store = Store(tmp_path / "proj")
    commands.init_project(store, "AudioOnly", force=True, now=T0)
    rid = recording.start(store, label="audio-only", now=T0)["recording"]["id"]
    for idx, chunk in enumerate(_make_webm_audio_chunks(tmp_path)):
        recording.append_audio(store, rid, chunk, "audio/webm", now=at(idx))
    recording.stop(store, rid, now=at(3))
    out = tmp_path / "title.mp4"
    res = commands.record_export(store, rid, out)
    assert res["source"] == "title" and res["frames"] == 1 and res["hasAudio"] is True
    _probe_mp4(out, expect_audio=True)


def test_http_and_cli_export_end_to_end(tmp_path):
    store, rid = _init_with_state(tmp_path / "proj")
    for idx, chunk in enumerate(_make_webm_audio_chunks(tmp_path)):
        recording.append_audio(store, rid, chunk, "audio/webm", now=at(idx))
    port = web.serve(store, "127.0.0.1", 0)

    # Active recording -> 409
    st, _, raw = _http_get(port, f"/api/recordings/{rid}/mp4")
    assert st == 409 and json.loads(raw)["error"]["code"] == "recording_active"

    recording.stop(store, rid, now=at(4))

    # Bad ids -> 404
    for bad in ("..", "%2e%2e", "rec-missing"):
        st, _, _ = _http_get(port, f"/api/recordings/{bad}/mp4")
        assert st == 404

    # Bad source -> 400
    st, _, raw = _http_get(port, f"/api/recordings/{rid}/mp4?source=bogus")
    assert st == 400 and json.loads(raw)["error"]["code"] == "bad_source"

    # Valid HTTP download
    st, hdrs, body = _http_get(port, f"/api/recordings/{rid}/mp4")
    assert st == 200
    assert hdrs["content-type"] == "video/mp4"
    assert hdrs["content-disposition"] == f'attachment; filename="{rid}.mp4"'
    http_out = tmp_path / "http.mp4"
    http_out.write_bytes(body)
    _probe_mp4(http_out, expect_audio=True)

    # Local CLI --json
    cli_out = tmp_path / "cli.mp4"
    proc = _run_cli(["--root", str(store.root), "--json", "record", "export", rid, "--out", str(cli_out)])
    assert proc.returncode == 0, proc.stderr
    info = json.loads(proc.stdout)
    assert info["id"] == rid and info["source"] == "states" and info["frames"] == 2 and info["hasAudio"] is True
    _probe_mp4(cli_out, expect_audio=True)

    # Local CLI text output
    txt_out = tmp_path / "cli-text.mp4"
    proc_txt = _run_cli(["--root", str(store.root), "record", "export", rid, "--out", str(txt_out)])
    assert proc_txt.returncode == 0, proc_txt.stderr
    assert str(txt_out) in proc_txt.stdout
    assert "states" in proc_txt.stdout and "2 frames" in proc_txt.stdout and ", audio" in proc_txt.stdout

    # Remote CLI (--url) download, file_exists guard, and --force overwrite
    rem_out = tmp_path / "remote.mp4"
    proc_rem = _run_cli(["--url", f"http://127.0.0.1:{port}", "--json", "record", "export", rid, "--out", str(rem_out)])
    assert proc_rem.returncode == 0, proc_rem.stderr
    rem_info = json.loads(proc_rem.stdout)
    assert rem_info["id"] == rid and rem_info["source"] == "states" and rem_info["frames"] == 2 and rem_info["hasAudio"] is True
    _probe_mp4(rem_out, expect_audio=True)

    proc_dup = _run_cli(["--url", f"http://127.0.0.1:{port}", "record", "export", rid, "--out", str(rem_out)])
    assert proc_dup.returncode == 1 and "file_exists" in proc_dup.stderr

    proc_force = _run_cli(
        ["--url", f"http://127.0.0.1:{port}", "--json", "record", "export", rid, "--out", str(rem_out), "--force"]
    )
    assert proc_force.returncode == 0, proc_force.stderr
    _probe_mp4(rem_out, expect_audio=True)
