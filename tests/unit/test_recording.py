"""TC-REC01..07, TC-REC09: recording core driven directly (spec/06-recording)."""

import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from metatrack import commands, recording as rec
from metatrack.errors import InvalidTransition, NotFound, ValidationError
from metatrack.store import Store

T0 = datetime(2026, 12, 5, 10, 46, 0, tzinfo=timezone.utc)
WEBM = b"\x1a\x45\xdf\xa3" + b"x" * 20
OGG = b"OggS" + b"x" * 20
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"x" * 10
JPG = b"\xff\xd8\xff\xe0" + b"j" * 20
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 20
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"w" * 10
MiB = 1024 * 1024


def at(sec):
    return T0 + timedelta(seconds=sec)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)


def code(exc):
    return exc.value.code


def files(store, rid, sub):
    d = store.recording_dir(rid) / sub
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else []


def lines(store, rid):
    p = store.recording_dir(rid) / "states.jsonl"
    return len(p.read_text().splitlines()) if p.exists() else 0


def snap_fn():
    return {"hash": "h", "root": "/x", "agents": []}


# --- TC-REC01 ---------------------------------------------------------------


def test_defaults_match_spec():
    assert rec.default_config() == {
        "maxDurationSec": 86400, "maxBytes": 512 * MiB, "maxTotalBytes": 4096 * MiB,
        "audio": True, "audioBitrate": 32000, "chunkSec": 10, "states": True,
        "stateEverySec": 60, "shots": False, "shotEverySec": 60, "shotMaxWidth": 1280,
        "shotQuality": 0.6, "shotMaxBytes": MiB,
    }
    rec.default_config()["audio"] = False
    assert rec.DEFAULTS["audio"] is True


@pytest.mark.parametrize("key", [k for k, v in rec.BOUNDS.items() if v[0] == "int"])
def test_int_bounds(key):
    _, lo, hi = rec.BOUNDS[key]
    assert rec.validate_config({key: lo})[key] == lo
    assert rec.validate_config({key: hi})[key] == hi
    for bad in (lo - 1, hi + 1):
        with pytest.raises(ValidationError) as e:
            rec.validate_config({key: bad})
        assert code(e) == "bad_config"
    for bad in (True, 1.5, "60", None):
        with pytest.raises(ValidationError):
            rec.validate_config({key: bad})


def test_shot_quality_bounds():
    assert rec.validate_config({"shotQuality": 0.1})["shotQuality"] == 0.1
    assert rec.validate_config({"shotQuality": 0.95})["shotQuality"] == 0.95
    for bad in (0.09, 0.0999, 0.96, 1, True, "0.5", float("nan"), float("inf")):
        with pytest.raises(ValidationError):
            rec.validate_config({"shotQuality": bad})


@pytest.mark.parametrize("key", [k for k, v in rec.BOUNDS.items() if v[0] == "bool"])
def test_bool_keys(key):
    assert rec.validate_config({key: False})[key] is False
    for bad in ("true", "on", 1, 0, None):
        with pytest.raises(ValidationError):
            rec.validate_config({key: bad})


def test_unknown_key_and_non_dict():
    with pytest.raises(ValidationError):
        rec.validate_config({"nope": 1})
    with pytest.raises(ValidationError):
        rec.validate_config([1])
    with pytest.raises(ValidationError):
        rec.validate_config({"stateEverySec": float("nan")})


def test_set_config_writes_only_non_defaults_and_reset(store):
    path = store.root / ".tracker" / "recording.json"
    assert rec.read_config(store) == rec.DEFAULTS
    out = rec.set_config(store, {"chunkSec": 5, "audio": True}, now=T0)
    assert out["config"]["chunkSec"] == 5
    assert json.loads(path.read_text()) == {"chunkSec": 5}
    rec.set_config(store, {"states": False}, now=T0)
    assert json.loads(path.read_text()) == {"chunkSec": 5, "states": False}
    rec.set_config(store, {"chunkSec": 10}, now=T0)
    assert json.loads(path.read_text()) == {"states": False}
    before = path.read_text()
    with pytest.raises(ValidationError):
        rec.set_config(store, {"chunkSec": 5, "bogus": 1}, now=T0)
    assert path.read_text() == before
    assert rec.set_config(store, {}, reset=True, now=T0)["config"] == rec.DEFAULTS
    assert not path.exists()
    rec.set_config(store, {"chunkSec": 5}, now=T0)
    rec.set_config(store, {"states": False}, reset=True, now=T0)
    assert json.loads(path.read_text()) == {"states": False}


def test_set_config_to_all_defaults_removes_file(store):
    path = store.root / ".tracker" / "recording.json"
    rec.set_config(store, {"chunkSec": 5}, now=T0)
    rec.set_config(store, {"chunkSec": 10}, now=T0)
    assert not path.exists()


@pytest.mark.parametrize("content", ["{not json", "[]", '{"chunkSec": 999}', '{"zzz": 1}', '"x"'])
def test_invalid_file_yields_defaults(store, content):
    path = store.root / ".tracker" / "recording.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    assert rec.read_config(store) == rec.DEFAULTS
    assert path.read_text() == content  # nothing written
    assert rec.start(store, now=T0)["recording"]["config"] == rec.DEFAULTS


# --- TC-REC02 ---------------------------------------------------------------


def test_start_stop_lifecycle(store):
    r = rec.start(store, label="demo", now=T0)["recording"]
    assert r["id"] == "rec-20261205-104600"
    assert r["label"] == "demo" and r["startedAt"].endswith("Z")
    assert r["stoppedAt"] is None
    assert rec.active(store)["id"] == r["id"]
    with pytest.raises(InvalidTransition) as e:
        rec.start(store, now=at(1))
    assert code(e) == "recording_active"
    with pytest.raises(InvalidTransition) as e:
        rec.delete(store, r["id"], now=at(2))
    assert code(e) == "recording_active"
    s = rec.stop(store, now=at(5))["recording"]
    assert s["stopReason"] == "user" and s["stoppedAt"]
    assert rec.active(store) is None
    again = rec.stop(store, r["id"], now=at(9))["recording"]
    assert again["stoppedAt"] == s["stoppedAt"]
    with pytest.raises(InvalidTransition) as e:
        rec.stop(store, now=at(9))
    assert code(e) == "not_recording"
    assert rec.delete(store, r["id"], now=at(10)) == {"deleted": r["id"]}
    assert not store.recording_dir(r["id"]).exists()
    assert rec.list_recordings(store)["recordings"] == []


def test_unknown_and_bad_ids(store):
    for rid in ("rec-20260101-000000", "../x", "", None, 5):
        with pytest.raises(NotFound) as e:
            rec.get(store, rid)
        assert code(e) == "unknown_recording"
        with pytest.raises(NotFound):
            rec.delete(store, rid, now=T0)
        if rid is not None:
            with pytest.raises(NotFound):
                rec.stop(store, rid, now=T0)
        with pytest.raises(NotFound):
            rec.audio_stream(store, rid)
        with pytest.raises(NotFound):
            rec.shot_path(store, rid, 1)
        with pytest.raises(NotFound):
            rec.read_states(store, rid)


@pytest.mark.parametrize("label", ["x" * 81, "a\nb", "tab\t", "\x00", 5, ["a"]])
def test_bad_label(store, label):
    with pytest.raises(ValidationError) as e:
        rec.start(store, label=label, now=T0)
    assert code(e) == "bad_label"
    assert rec.list_recordings(store)["recordings"] == []


def test_label_edges(store):
    assert rec.start(store, label="x" * 80, now=T0)["recording"]["label"] == "x" * 80
    rec.stop(store, now=T0)
    assert rec.start(store, label="héllo ✓", now=at(1))["recording"]["label"] == "héllo ✓"


def test_id_collision_suffix(store):
    ids = []
    for _ in range(3):
        ids.append(rec.start(store, now=T0)["recording"]["id"])
        rec.stop(store, now=T0)
    assert ids == ["rec-20261205-104600", "rec-20261205-104600-2", "rec-20261205-104600-3"]
    assert all(rec.ID_RE.match(i) for i in ids)
    assert [m["id"] for m in rec.list_recordings(store)["recordings"]] == ids[::-1]


def test_snapshot_changes_on_lifecycle_not_on_chunks(store):
    def h():
        return commands.snapshot(store, now=T0)["studio"]["recording"]

    assert h() == {"active": None, "count": 0}
    s0 = commands.snapshot(store, now=T0)
    r = rec.start(store, now=T0)["recording"]
    assert h() == {"active": r["id"], "count": 1}
    s1 = commands.snapshot(store, now=T0)
    assert s1["hash"] != s0["hash"]
    rec.append_audio(store, r["id"], WEBM, "audio/webm", now=at(1))
    rec.append_audio(store, r["id"], b"more", "audio/webm", now=at(2))
    rec.append_state(store, r["id"], snap_fn(), now=at(3))
    assert commands.snapshot(store, now=T0)["hash"] == s1["hash"]
    rec.stop(store, now=at(4))
    s2 = commands.snapshot(store, now=T0)
    assert s2["hash"] != s1["hash"]
    assert s2["studio"]["recording"] == {"active": None, "count": 1}
    rec.delete(store, r["id"], now=at(5))
    s3 = commands.snapshot(store, now=T0)
    assert s3["studio"]["recording"] == {"active": None, "count": 0}
    assert s3["hash"] != s2["hash"]


def test_meta_has_spec_fields_and_start_config_frozen(store):
    rec.set_config(store, {"chunkSec": 5}, now=T0)
    r = rec.start(store, now=T0)["recording"]
    assert set(r) == {
        "id", "label", "startedAt", "stoppedAt", "stopReason", "config", "bytes",
        "audioChunks", "audioMime", "audioBytes", "shots", "shotBytes", "states",
        "stateBytes", "lastStateAt", "lastShotAt", "lastAudioAt"}
    assert r["config"]["chunkSec"] == 5
    rec.set_config(store, {"chunkSec": 7, "maxDurationSec": 60}, now=T0)
    assert rec.get(store, r["id"])["config"]["chunkSec"] == 5
    # the old 24h limit still applies to the running recording
    out = rec.append_audio(store, r["id"], WEBM, "audio/webm", now=at(3600))
    assert out["stopped"] is False
    rec.stop(store, now=at(3600))
    assert rec.start(store, now=at(3601))["recording"]["config"]["maxDurationSec"] == 60


def test_stop_bad_reason(store):
    rec.start(store, now=T0)
    with pytest.raises(ValidationError):
        rec.stop(store, reason="bogus", now=T0)


def test_list_newest_first_and_totals(store):
    a = rec.start(store, now=T0)["recording"]["id"]
    rec.append_audio(store, a, WEBM, "audio/webm", now=at(1))
    rec.stop(store, now=at(2))
    b = rec.start(store, now=at(10))["recording"]["id"]
    out = rec.list_recordings(store)
    assert [m["id"] for m in out["recordings"]] == [b, a]
    assert out["active"] == b and out["totalBytes"] == len(WEBM)
    assert out["config"] == rec.DEFAULTS


# --- appends / not recording -------------------------------------------------


def test_append_after_stop_is_not_recording(store):
    r = rec.start(store, now=T0)["recording"]["id"]
    rec.stop(store, now=at(1))
    for call in (
        lambda: rec.append_audio(store, r, WEBM, "audio/webm", now=at(2)),
        lambda: rec.append_shot(store, r, JPG, "image/jpeg", now=at(2)),
        lambda: rec.append_state(store, r, snap_fn(), now=at(2)),
    ):
        with pytest.raises(InvalidTransition) as e:
            call()
        assert code(e) == "not_recording"
    assert files(store, r, "audio") == [] and lines(store, r) == 0


def test_append_state_validates_and_strips_root(store):
    r = rec.start(store, now=T0)["recording"]["id"]
    with pytest.raises(ValidationError):
        rec.append_state(store, r, [1], now=at(1))
    rec.append_state(store, r, {"hash": "abc", "root": "/secret", "k": 1}, now=at(1))
    (frame,) = rec.read_states(store, r)
    assert frame["hash"] == "abc" and "root" not in frame["snapshot"] and frame["snapshot"]["k"] == 1
    assert frame["t"].endswith("Z")
    m = rec.get(store, r)
    assert m["states"] == 1 and m["bytes"] == m["stateBytes"] > 0


# --- TC-REC03 ---------------------------------------------------------------


def start_short(store, **cfg):
    rec.set_config(store, cfg, now=T0)
    return rec.start(store, now=T0)["recording"]["id"]


def test_max_duration_on_append(store):
    r = start_short(store, maxDurationSec=60, shots=True)
    rec.append_audio(store, r, WEBM, "audio/webm", now=at(59))
    rec.append_state(store, r, snap_fn(), now=at(59))
    assert (len(files(store, r, "audio")), lines(store, r)) == (1, 1)
    out = rec.append_audio(store, r, b"zz", "audio/webm", now=at(60))
    assert out["stopped"] is True
    assert out["recording"]["stopReason"] == "max_duration"
    assert (len(files(store, r, "audio")), lines(store, r)) == (1, 1)
    with pytest.raises(InvalidTransition):
        rec.append_audio(store, r, b"zz", "audio/webm", now=at(61))
    assert rec.get(store, r)["audioChunks"] == 1


@pytest.mark.parametrize("kind", ["shot", "state"])
def test_max_duration_other_appends(store, kind):
    r = start_short(store, maxDurationSec=60)
    if kind == "shot":
        out = rec.append_shot(store, r, JPG, "image/jpeg", now=at(60))
        assert files(store, r, "shots") == []
    else:
        out = rec.append_state(store, r, snap_fn(), now=at(100))
        assert lines(store, r) == 0
    assert out["stopped"] and out["recording"]["stopReason"] == "max_duration"


def test_max_duration_on_tick(store):
    r = start_short(store, maxDurationSec=60)
    m = rec.tick(store, now=at(0), snapshot_fn=snap_fn)
    assert m["states"] == 1
    m = rec.tick(store, now=at(60), snapshot_fn=snap_fn)
    assert m["stopReason"] == "max_duration" and m["states"] == 1
    assert lines(store, r) == 1
    assert rec.tick(store, now=at(61), snapshot_fn=snap_fn) is None


def test_tick_without_recording(store):
    assert rec.tick(store, now=T0, snapshot_fn=lambda: 1 / 0) is None


# --- TC-REC04 ---------------------------------------------------------------


def test_max_bytes(store):
    r = start_short(store, maxBytes=MiB, states=False)
    big = WEBM + b"\0" * (MiB // 2 - len(WEBM))
    rec.append_audio(store, r, big, "audio/webm", now=at(1))
    rec.append_audio(store, r, big, "audio/webm", now=at(2))  # exactly MiB: allowed
    assert rec.get(store, r)["bytes"] == MiB
    before = (files(store, r, "audio"), lines(store, r))
    out = rec.append_audio(store, r, b"x", "audio/webm", now=at(3))
    assert out["stopped"] and out["recording"]["stopReason"] == "max_bytes"
    assert (files(store, r, "audio"), lines(store, r)) == before
    assert rec.get(store, r)["bytes"] == MiB


def test_max_bytes_state_and_shot_write_nothing(store):
    r = start_short(store, maxBytes=MiB)
    rec.append_audio(store, r, WEBM + b"\0" * (MiB - len(WEBM)), "audio/webm", now=at(1))
    out = rec.append_state(store, r, snap_fn(), now=at(2))
    assert out["stopped"] and lines(store, r) == 0
    assert len(files(store, r, "audio")) == 1


def test_max_bytes_via_tick_stops_without_frame(store):
    r = start_short(store, maxBytes=MiB)
    rec.append_audio(store, r, WEBM + b"\0" * (MiB - len(WEBM)), "audio/webm", now=at(1))
    m = rec.tick(store, now=at(2), snapshot_fn=snap_fn)
    assert m["stopReason"] == "max_bytes" and lines(store, r) == 0


def test_max_total_and_quota_full(store):
    rec.set_config(store, {"maxTotalBytes": MiB, "states": False}, now=T0)
    a = rec.start(store, now=T0)["recording"]["id"]
    half = WEBM + b"\0" * (600 * 1024 - len(WEBM))
    rec.append_audio(store, a, half, "audio/webm", now=at(1))
    rec.stop(store, now=at(2))
    b = rec.start(store, now=at(10))["recording"]["id"]  # 600K < 1 MiB: allowed
    before = files(store, b, "audio")
    out = rec.append_audio(store, b, half, "audio/webm", now=at(11))
    assert out["stopped"] and out["recording"]["stopReason"] == "max_total"
    assert files(store, b, "audio") == before == []
    assert rec.get(store, b)["bytes"] == 0
    # fill to exactly the quota using a fresh recording
    rec.delete(store, b, now=at(12))
    c = rec.start(store, now=at(20))["recording"]["id"]
    rest = WEBM + b"\0" * (MiB - 600 * 1024 - len(WEBM))
    assert rec.append_audio(store, c, rest, "audio/webm", now=at(21))["stopped"] is False
    rec.stop(store, now=at(22))
    with pytest.raises(ValidationError) as e:
        rec.start(store, now=at(30))
    assert code(e) == "quota_full"
    rec.delete(store, c, now=at(31))
    rec.start(store, now=at(32))


# --- TC-REC05 ---------------------------------------------------------------


def fresh(store):
    return rec.start(store, now=T0)["recording"]["id"]


@pytest.mark.parametrize("mime", ["audio/wav", "video/webm", "", None, "audio/", "image/png", 5])
def test_audio_bad_mime(store, mime):
    r = fresh(store)
    with pytest.raises(ValidationError) as e:
        rec.append_audio(store, r, WEBM, mime, now=at(1))
    assert code(e) == "bad_media"
    assert files(store, r, "audio") == []


@pytest.mark.parametrize("mime,data", [
    ("audio/webm", OGG), ("audio/ogg", WEBM), ("audio/mp4", WEBM),
    ("audio/webm", b"1A45"), ("audio/mp4", b"ftyp" + b"\0" * 8), ("audio/ogg", b"Ogg"),
])
def test_audio_bad_magic(store, mime, data):
    r = fresh(store)
    with pytest.raises(ValidationError) as e:
        rec.append_audio(store, r, data, mime, now=at(1))
    assert code(e) == "bad_media"
    assert files(store, r, "audio") == [] and rec.get(store, r)["audioMime"] is None


def test_audio_empty_and_oversize(store):
    r = fresh(store)
    with pytest.raises(ValidationError) as e:
        rec.append_audio(store, r, b"", "audio/webm", now=at(1))
    assert code(e) == "empty_chunk"
    with pytest.raises(ValidationError) as e:
        rec.append_audio(store, r, WEBM + b"\0" * (rec.AUDIO_CHUNK_MAX - len(WEBM) + 1), "audio/webm", now=at(1))
    assert code(e) == "body_too_large"
    ok = WEBM + b"\0" * (rec.AUDIO_CHUNK_MAX - len(WEBM))
    rec.append_audio(store, r, ok, "audio/webm", now=at(2))
    assert rec.get(store, r)["audioBytes"] == rec.AUDIO_CHUNK_MAX
    assert len(files(store, r, "audio")) == 1


def test_audio_mime_change_and_codecs(store):
    r = fresh(store)
    rec.append_audio(store, r, WEBM, "audio/webm;codecs=opus", now=at(1))
    assert rec.get(store, r)["audioMime"] == "audio/webm"
    with pytest.raises(ValidationError) as e:
        rec.append_audio(store, r, OGG, "audio/ogg", now=at(2))
    assert code(e) == "bad_media"
    rec.append_audio(store, r, b"rest", "Audio/WebM; codecs=opus", now=at(3))  # no magic needed after the first
    assert rec.get(store, r)["audioChunks"] == 2
    assert files(store, r, "audio") == ["000001.webm", "000002.webm"]


@pytest.mark.parametrize("mime,data,ext", [("audio/ogg", OGG, "ogg"), ("audio/mp4", MP4, "m4a")])
def test_audio_other_containers(store, mime, data, ext):
    r = fresh(store)
    rec.append_audio(store, r, data, mime, now=at(1))
    assert files(store, r, "audio") == [f"000001.{ext}"]


@pytest.mark.parametrize("mime,data", [("image/gif", JPG), ("audio/webm", JPG), ("", JPG), (None, JPG)])
def test_shot_bad_mime(store, mime, data):
    r = fresh(store)
    with pytest.raises(ValidationError) as e:
        rec.append_shot(store, r, data, mime, now=at(1))
    assert code(e) == "bad_media"


@pytest.mark.parametrize("mime,data", [
    ("image/jpeg", PNG), ("image/png", JPG), ("image/webp", PNG),
    ("image/webp", b"RIFF\0\0\0\0WEBX"), ("image/png", b"\x89PNG"),
])
def test_shot_bad_magic(store, mime, data):
    r = fresh(store)
    with pytest.raises(ValidationError) as e:
        rec.append_shot(store, r, data, mime, now=at(1))
    assert code(e) == "bad_media"
    assert files(store, r, "shots") == []


def test_shot_empty_and_oversize(store):
    r = start_short(store, shotMaxBytes=16 * 1024)
    with pytest.raises(ValidationError):
        rec.append_shot(store, r, b"", "image/jpeg", now=at(1))
    with pytest.raises(ValidationError) as e:
        rec.append_shot(store, r, JPG + b"\0" * (16 * 1024 - len(JPG) + 1), "image/jpeg", now=at(1))
    assert code(e) == "body_too_large"
    assert files(store, r, "shots") == []
    rec.append_shot(store, r, JPG + b"\0" * (16 * 1024 - len(JPG)), "image/jpeg", now=at(1))
    assert files(store, r, "shots") == ["000001.jpg"]


# --- TC-REC06 ---------------------------------------------------------------


def test_shot_too_soon(store):
    r = start_short(store, shotEverySec=60, shots=True)
    rec.append_shot(store, r, JPG, "image/jpeg", now=at(0))
    for t in (0, 15, 29.9):
        with pytest.raises(ValidationError) as e:
            rec.append_shot(store, r, PNG, "image/png", now=at(t))
        assert code(e) == "too_soon"
    assert files(store, r, "shots") == ["000001.jpg"]
    rec.append_shot(store, r, PNG, "image/png", now=at(30))
    rec.append_shot(store, r, WEBP, "image/webp", now=at(60))
    assert files(store, r, "shots") == ["000001.jpg", "000002.png", "000003.webp"]
    m = rec.get(store, r)
    assert m["shots"] == 3 and m["shotBytes"] == len(JPG) + len(PNG) + len(WEBP)
    assert m["bytes"] == m["shotBytes"]


# --- TC-REC07 ---------------------------------------------------------------


def test_tick_state_cadence(store):
    r = start_short(store, stateEverySec=60)
    for t, expect in [(0, 1), (1, 1), (59, 1), (60, 2), (100, 2), (119, 2), (120, 3)]:
        m = rec.tick(store, now=at(t), snapshot_fn=snap_fn)
        assert m["states"] == expect, t
    assert lines(store, r) == 3
    assert [f["t"] for f in rec.read_states(store, r)] == [
        "2026-12-05T10:46:00.000Z", "2026-12-05T10:47:00.000Z", "2026-12-05T10:48:00.000Z"]
    assert rec.read_states(store, r, limit=2)[0]["t"].startswith("2026-12-05T10:47")


def test_tick_states_off(store):
    r = start_short(store, states=False)
    for t in (0, 60, 600):
        m = rec.tick(store, now=at(t), snapshot_fn=lambda: 1 / 0)
        assert m["states"] == 0
    assert lines(store, r) == 0
    assert not (store.recording_dir(r) / "states.jsonl").exists()


def test_tick_does_not_call_snapshot_when_not_due(store):
    start_short(store)
    rec.tick(store, now=at(0), snapshot_fn=snap_fn)
    rec.tick(store, now=at(10), snapshot_fn=lambda: 1 / 0)


# --- shot_path / read_states / status_line -----------------------------------


def test_shot_path_bounds_and_symlink(store, tmp_path):
    r = start_short(store, shotEverySec=5)
    rec.append_shot(store, r, JPG, "image/jpeg", now=at(0))
    rec.append_shot(store, r, PNG, "image/png", now=at(10))
    mime, p = rec.shot_path(store, r, 1)
    assert mime == "image/jpeg" and p.read_bytes() == JPG
    assert rec.shot_path(store, r, 2)[0] == "image/png"
    for n in (0, -1, True, False, 3, 1.0, "1", None):
        with pytest.raises(NotFound) as e:
            rec.shot_path(store, r, n)
        assert code(e) == "unknown_shot"
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(JPG)
    victim = store.recording_dir(r) / "shots" / "000002.png"
    victim.unlink()
    os.symlink(outside, victim)
    with pytest.raises(NotFound):
        rec.shot_path(store, r, 2)


def test_audio_stream_none_and_order(store):
    r = fresh(store)
    with pytest.raises(NotFound):
        rec.audio_stream(store, r)
    chunks = [WEBM] + [bytes([i]) * (i + 3) for i in range(1, 12)]
    for i, c in enumerate(chunks):
        rec.append_audio(store, r, c, "audio/webm", now=at(i))
    mime, paths = rec.audio_stream(store, r)
    assert mime == "audio/webm" and len(paths) == 12
    assert [p.name for p in paths] == [f"{i:06d}.webm" for i in range(1, 13)]
    assert b"".join(p.read_bytes() for p in paths) == b"".join(chunks)


def test_read_states_skips_garbage(store):
    r = fresh(store)
    rec.append_state(store, r, snap_fn(), now=at(1))
    with open(store.recording_dir(r) / "states.jsonl", "ab") as f:
        f.write(b"not json\n[1]\n\xff\xfe\n")
    rec.append_state(store, r, snap_fn(), now=at(2))
    assert len(rec.read_states(store, r)) == 2


def test_status_line(store):
    assert rec.status_line(None, now=T0) == "not recording"
    r = fresh(store)
    meta = rec.get(store, r)
    assert rec.status_line(meta, now=at(3723)) == f"rec {r} 01:02:03 0 B of 512.0 MiB, stops at 24h"
    rec.append_audio(store, r, WEBM + b"\0" * (12 * MiB // 10), "audio/webm", now=at(1))
    assert "1.2 MiB of 512.0 MiB" in rec.status_line(rec.get(store, r), now=at(5))
    rec.stop(store, now=at(6))
    assert rec.status_line(rec.get(store, r), now=at(7)) == "not recording"
