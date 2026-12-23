"""Unit tests for Wave G MP4 export (renderer, durations, source selection, errors)."""

from __future__ import annotations

import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from metatrack import commands, mp4, recording
from metatrack.errors import InvalidTransition, NotFound, ValidationError
from metatrack.store import Store

T0 = datetime(2026, 12, 5, 10, 0, 0, tzinfo=timezone.utc)
JPG = b"\xff\xd8\xff\xe0" + b"j" * 32
WEBM = b"\x1a\x45\xdf\xa3" + b"w" * 32
HEADER = f"P6\n{mp4.WIDTH} {mp4.HEIGHT}\n255\n".encode("ascii")
EXPECTED_LEN = len(HEADER) + mp4.WIDTH * mp4.HEIGHT * 3


def at(sec: int) -> datetime:
    return T0 + timedelta(seconds=sec)


def _sample_frame(project: str = "Demo", msg: str = "working", n_agents: int = 2) -> dict:
    agents = [
        {
            "id": f"agent-{i}",
            "phase": f"p{i % 3}",
            "state": ("done", "running", "blocked", "failed", "queued")[i % 5],
            "pct": (i * 17) % 101,
            "lastMsg": msg,
        }
        for i in range(n_agents)
    ]
    return {
        "t": "2026-12-05T10:00:10.000Z",
        "hash": "abc",
        "snapshot": {
            "project": project,
            "serverTime": "2026-12-05T10:00:10.000Z",
            "counts": {"running": 1, "blocked": 1, "failed": 0, "done": 1, "queued": 0},
            "progress": 55.0,
            "agents": agents,
            "checks": [
                {"name": "unit", "status": "pass"},
                {"name": "lint", "status": "fail"},
            ],
            "tokenSummary": {"totals": {"total": 1234, "estCostUsd": 0.42}},
        },
    }


def _meta(rec_id: str = "rec-20261205-100000", *, stopped: str | None = "2026-12-05T10:01:00.000Z") -> dict:
    return {
        "id": rec_id,
        "label": "demo",
        "startedAt": "2026-12-05T10:00:00.000Z",
        "stoppedAt": stopped,
        "stopReason": "user" if stopped else None,
        "config": recording.default_config(),
        "audioChunks": 0,
        "audioBytes": 0,
        "shots": 0,
        "states": 0,
    }


def _make_rec(tmp_path: Path, *, shots: int = 0, states: int = 0, audio: int = 0, stop: bool = True) -> tuple[Store, str]:
    store = Store(tmp_path)
    commands.init_project(store, "Proj", force=True, now=T0)
    rid = recording.start(store, label="lbl", now=T0)["recording"]["id"]
    for i in range(shots):
        recording.append_shot(store, rid, JPG, "image/jpeg", now=at(i * 60))
    for i in range(states):
        recording.append_state(store, rid, _sample_frame()["snapshot"], now=at(i * 30))
    for i in range(audio):
        chunk = WEBM if i == 0 else b"x" * 32
        recording.append_audio(store, rid, chunk, "audio/webm", now=at(i * 5))
    if stop:
        recording.stop(store, rid, now=at(120))
    return store, rid


# --- PPM renderer & sanitization --------------------------------------------


def test_render_state_frame_header_length_and_determinism():
    meta = _meta()
    frame = _sample_frame()
    raw1 = mp4.render_state_frame(meta, frame)
    raw2 = mp4.render_state_frame(meta, frame)
    assert raw1.startswith(HEADER)
    assert len(raw1) == EXPECTED_LEN
    assert raw1 == raw2


def test_render_state_frame_sanitizes_non_ascii_and_handles_edge_counts():
    meta = _meta()
    dirty = _sample_frame(project="Café 🚀\n", msg="héllo\tworld ✓", n_agents=20)
    dirty["snapshot"]["checks"].append({"name": "chk-π", "status": "running"})
    clean = _sample_frame(project="Caf? ??", msg="h?llo?world ?", n_agents=20)
    clean["snapshot"]["checks"].append({"name": "chk-?", "status": "running"})
    assert mp4.sanitize_ascii("Café\n\t~") == "Caf???~"
    assert mp4.render_state_frame(meta, dirty) == mp4.render_state_frame(meta, clean)

    empty = {"t": "2026-12-05T10:00:10.000Z", "snapshot": {"agents": [], "checks": []}}
    raw = mp4.render_state_frame(meta, empty)
    assert raw.startswith(HEADER) and len(raw) == EXPECTED_LEN


def test_render_title_frame_header_and_length():
    meta = _meta()
    meta["audioChunks"] = 3
    meta["audioBytes"] = 4096
    raw = mp4.render_title_frame(meta)
    assert raw.startswith(HEADER)
    assert len(raw) == EXPECTED_LEN


# --- Duration calculations --------------------------------------------------


def test_compute_durations_states():
    meta = _meta(stopped="2026-12-05T10:00:25.000Z")
    frames = [
        {"t": "2026-12-05T10:00:00.000Z"},
        {"t": "2026-12-05T10:00:00.400Z"},  # <1s clamped to 1.0
        {"t": "2026-12-05T10:00:10.400Z"},
    ]
    assert mp4.compute_durations("states", meta, frames=frames) == [1.0, 10.0, 14.6]

    # stoppedAt earlier than last frame falls back to stateEverySec
    meta_early = _meta(stopped="2026-12-05T10:00:05.000Z")
    meta_early["config"]["stateEverySec"] = 45
    assert mp4.compute_durations("states", meta_early, frames=frames) == [1.0, 10.0, 45.0]


def test_compute_durations_shots():
    meta = _meta(stopped="2026-12-05T10:01:00.000Z")
    assert mp4.compute_durations("shots", meta, shot_count=3) == [20.0, 20.0, 20.0]

    # Clamped to >= 1.0s per shot
    meta_short = _meta(stopped="2026-12-05T10:00:01.000Z")
    assert mp4.compute_durations("shots", meta_short, shot_count=4) == [1.0, 1.0, 1.0, 1.0]

    # Unparseable timestamps fall back to shotEverySec
    meta_bad = {**_meta(), "startedAt": "bad", "stoppedAt": "bad"}
    meta_bad["config"]["shotEverySec"] = 30
    assert mp4.compute_durations("shots", meta_bad, shot_count=2) == [30.0, 30.0]


def test_compute_durations_title():
    meta = _meta(stopped="2026-12-05T10:00:15.000Z")
    assert mp4.compute_durations("title", meta) == [15.0]

    meta_short = _meta(stopped="2026-12-05T10:00:00.200Z")
    assert mp4.compute_durations("title", meta_short) == [1.0]

    meta_bad = {**_meta(), "startedAt": "", "stoppedAt": None}
    assert mp4.compute_durations("title", meta_bad) == [1.0]


# --- Source selection & error paths (mocked ffmpeg) -------------------------


def _fake_ffmpeg(calls: list[dict], *, returncode: int = 0, stderr: bytes = b"", create_out: bool = True):
    def _run(argv, cwd=None, shell=False, stdin=None, capture_output=False, timeout=None):
        assert shell is False
        assert stdin == subprocess.DEVNULL
        ffconcat = (Path(cwd) / "frames.ffconcat").read_text(encoding="utf-8")
        calls.append({"argv": list(argv), "cwd": str(cwd), "ffconcat": ffconcat, "timeout": timeout})
        if create_out and returncode == 0:
            (Path(cwd) / "out.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 64)
        return SimpleNamespace(returncode=returncode, stdout=b"", stderr=stderr)

    return _run


def test_auto_source_priority_and_ffconcat(tmp_path, monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(subprocess, "run", _fake_ffmpeg(calls))

    store, rid = _make_rec(tmp_path / "both", shots=2, states=2, audio=1)
    out = mp4.export_mp4(store, rid, tmp_path / "both.mp4", ffmpeg_bin="/usr/bin/ffmpeg")
    assert out["source"] == "shots" and out["frames"] == 2 and out["hasAudio"] is True
    assert "ffconcat version 1.0" in calls[-1]["ffconcat"]
    lines = calls[-1]["ffconcat"].strip().splitlines()
    assert lines[0] == "ffconcat version 1.0"
    assert lines[1] == "file shot-000001.jpg"
    assert lines[-1] == "file shot-000002.jpg"
    assert "audio.webm" in calls[-1]["argv"]
    assert "-c:a" in calls[-1]["argv"]

    store_st, rid_st = _make_rec(tmp_path / "states", shots=0, states=2, audio=0)
    out_st = mp4.export_mp4(store_st, rid_st, tmp_path / "states.mp4", ffmpeg_bin="/usr/bin/ffmpeg")
    assert out_st["source"] == "states" and out_st["frames"] == 2 and out_st["hasAudio"] is False
    assert "file frame-000001.ppm" in calls[-1]["ffconcat"]
    assert "-c:a" not in calls[-1]["argv"]

    store_au, rid_au = _make_rec(tmp_path / "audio", shots=0, states=0, audio=2)
    out_au = mp4.export_mp4(store_au, rid_au, tmp_path / "audio.mp4", ffmpeg_bin="/usr/bin/ffmpeg")
    assert out_au["source"] == "title" and out_au["frames"] == 1 and out_au["hasAudio"] is True
    assert "file frame-000001.ppm" in calls[-1]["ffconcat"]


def test_export_errors(tmp_path, monkeypatch):
    store, rid = _make_rec(tmp_path / "empty", shots=0, states=0, audio=0)
    for bad_id in ("../x", "rec-missing"):
        with pytest.raises(NotFound) as e:
            mp4.export_mp4(store, bad_id, tmp_path / "o.mp4", ffmpeg_bin="/usr/bin/ffmpeg")
        assert e.value.code == "unknown_recording"

    with pytest.raises(ValidationError) as e:
        mp4.export_mp4(store, rid, tmp_path / "o.mp4", source="bogus", ffmpeg_bin="/usr/bin/ffmpeg")
    assert e.value.code == "bad_source"

    with pytest.raises(ValidationError) as e:
        mp4.export_mp4(store, rid, tmp_path / "o.mp4", ffmpeg_bin="/usr/bin/ffmpeg")
    assert e.value.code == "empty_recording"

    for forced in ("shots", "states"):
        with pytest.raises(NotFound) as e:
            mp4.export_mp4(store, rid, tmp_path / "o.mp4", source=forced, ffmpeg_bin="/usr/bin/ffmpeg")
        assert e.value.code == "no_media"

    store_act, rid_act = _make_rec(tmp_path / "active", states=1, stop=False)
    with pytest.raises(InvalidTransition) as e:
        mp4.export_mp4(store_act, rid_act, tmp_path / "o.mp4", ffmpeg_bin="/usr/bin/ffmpeg")
    assert e.value.code == "recording_active"

    store_ok, rid_ok = _make_rec(tmp_path / "ok", states=1)
    monkeypatch.setattr(mp4.shutil, "which", lambda _name: None)
    with pytest.raises(ValidationError) as e:
        mp4.export_mp4(store_ok, rid_ok, tmp_path / "o.mp4")
    assert e.value.code == "missing_ffmpeg"

    target_dir = tmp_path / "adir"
    target_dir.mkdir()
    with pytest.raises(ValidationError) as e:
        mp4.export_mp4(store_ok, rid_ok, target_dir, ffmpeg_bin="/usr/bin/ffmpeg")
    assert e.value.code == "bad_path"

    existing = tmp_path / "exists.mp4"
    existing.write_bytes(b"old")
    with pytest.raises(ValidationError) as e:
        mp4.export_mp4(store_ok, rid_ok, existing, ffmpeg_bin="/usr/bin/ffmpeg")
    assert e.value.code == "file_exists"

    calls: list[dict] = []
    monkeypatch.setattr(subprocess, "run", _fake_ffmpeg(calls))
    out = mp4.export_mp4(store_ok, rid_ok, existing, force=True, ffmpeg_bin="/usr/bin/ffmpeg")
    assert out["bytes"] > 0 and existing.read_bytes()[4:8] == b"ftyp"

    fail_out = tmp_path / "fail.mp4"
    monkeypatch.setattr(subprocess, "run", _fake_ffmpeg(calls, returncode=1, stderr=b"line1\nboom error\n"))
    with pytest.raises(ValidationError) as e:
        mp4.export_mp4(store_ok, rid_ok, fail_out, ffmpeg_bin="/usr/bin/ffmpeg")
    assert e.value.code == "export_failed" and "boom error" in str(e.value)
    assert not fail_out.exists()

    def _timeout(*_a, **_kw):
        raise subprocess.TimeoutExpired(cmd=["ffmpeg"], timeout=300)

    monkeypatch.setattr(subprocess, "run", _timeout)
    with pytest.raises(ValidationError) as e:
        mp4.export_mp4(store_ok, rid_ok, fail_out, ffmpeg_bin="/usr/bin/ffmpeg")
    assert e.value.code == "export_failed" and "timed out" in str(e.value)
