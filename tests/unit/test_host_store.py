"""TC-HOST04..06. Host records, register/add/rm, and where each agent runs."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from metatrack import commands
from metatrack.errors import NotFound, ValidationError
from metatrack.hosts import DictProbe
from metatrack.store import Store

NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
PROBES = Path(__file__).resolve().parents[1] / "fixtures" / "probes"


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path)
    commands.init_project(s, "P", force=True, now=NOW)
    return s


def _host(**kw):
    return {"id": "build-arm1", "kind": "vm", "arch": "aarch64", "os": "linux", "cpus": 16, **kw}


def test_tc_host04_last_write_wins(store):
    h1 = commands.register_host(store, _host(), remote=False, via="local", now=NOW)["snapshotHash"]
    h2 = commands.register_host(store, _host(cpus=32), remote=False, via="local", now=NOW)["snapshotHash"]
    files = list((store.root / ".tracker" / "hosts").iterdir())
    assert [p.name for p in files] == ["build-arm1.json"]
    assert json.loads(files[0].read_text())["cpus"] == 32
    assert h1 != h2


@pytest.mark.parametrize("bad,code", [
    ({"parent": "build-arm1"}, "bad_host"),
    ({"kind": "mainframe"}, "bad_host"),
    ({"arch": "amd64"}, "bad_host"),
    ({"cpus": -1}, "bad_host"),
    ({"cpus": True}, "bad_host"),
    ({"emulated": "yes"}, "bad_host"),
    ({"virt": "bochs"}, "bad_host"),
    ({"parent": "../x"}, "bad_host"),
    ({"id": "../x"}, "bad_id"),
    ({"osName": 5}, "bad_host"),
])
def test_tc_host05_validation(store, bad, code):
    with pytest.raises(ValidationError) as e:
        commands.register_host(store, _host(**bad), remote=False, via="local", now=NOW)
    assert e.value.code == code
    assert store.read_hosts() == []


def test_tc_host05_unknown_keys_dropped_and_server_fields_win(store):
    rec = commands.register_host(store, _host(ip="10.0.0.8", mac="52:54:00:00:00:01", remote=True,
                                              via="shared-fs", t="1999-01-01T00:00:00.000Z"),
                                 remote=False, via="local", now=NOW)["host"]
    assert "ip" not in rec and "mac" not in rec
    assert rec["remote"] is False and rec["via"] == "local" and rec["t"] == "2026-12-05T12:00:00.000Z"
    with pytest.raises(ValidationError):
        commands.register_host(store, _host(), remote=False, via="carrier-pigeon", now=NOW)


def test_label_and_parent_carry_over(store):
    commands.add_host(store, "aws", "cloud", parent=None, label="AWS", now=NOW)
    commands.add_host(store, "build-arm1", "vm", parent="aws", label="Graviton", now=NOW)
    rec = commands.register_host(store, _host(), remote=False, via="local", now=NOW)["host"]
    assert rec["parent"] == "aws" and rec["label"] == "Graviton"
    rec = commands.register_host(store, _host(parent=None), remote=False, via="local", now=NOW)["host"]
    assert rec["parent"] is None


def test_add_keeps_detected_facts(store):
    commands.register_host(store, _host(), remote=True, via="ssh-tunnel", now=NOW)
    rec = commands.add_host(store, "build-arm1", "vm", parent=None, label="moved", now=NOW)["host"]
    assert rec["arch"] == "aarch64" and rec["cpus"] == 16 and rec["remote"] is True and rec["via"] == "ssh-tunnel"
    with pytest.raises(ValidationError):
        commands.add_host(store, "x", "wsl", parent=None, label="", now=NOW)


def test_remove(store):
    commands.add_host(store, "aws", "cloud", parent=None, label="", now=NOW)
    commands.register_host(store, _host(parent="aws"), remote=False, via="local", now=NOW)
    commands.remove_host(store, "aws", now=NOW)
    assert [h["id"] for h in store.read_hosts()] == ["build-arm1"]
    with pytest.raises(NotFound) as e:
        commands.remove_host(store, "aws", now=NOW)
    assert e.value.code == "unknown_host"


def test_register_local_host_from_probe(store):
    probe = DictProbe(json.loads((PROBES / "docker-arm64.json").read_text()))
    with pytest.raises(ValidationError) as e:  # container hostname 3f2a9c1d7b44 is a valid id; force a bad one
        commands.register_local_host(store, as_id="no good", parent=None, label=None, now=NOW, probe=probe)
    assert e.value.code == "bad_id"
    rec = commands.register_local_host(store, as_id=None, parent="build-arm1", label="ci box", now=NOW,
                                       probe=probe)["host"]
    assert rec["id"] == "3f2a9c1d7b44" and rec["kind"] == "container" and rec["via"] == "shared-fs"
    assert rec["parent"] == "build-arm1" and rec["label"] == "ci box"


def test_corrupt_or_misnamed_host_files_are_skipped(store):
    d = store.root / ".tracker" / "hosts"
    d.mkdir(parents=True)
    (d / "a.json").write_text("{not json")
    (d / "b.json").write_text(json.dumps({"id": "c"}))
    (d / "d.json").write_text(json.dumps({"id": "d", "kind": "metal"}))
    assert [h["id"] for h in store.read_hosts()] == ["d"]


def test_tc_host06_event_host_wins_and_moved(store):
    plan = store.load_plan()
    plan["agents"] = [{"id": "api", "host": "B"}, {"id": "web", "host": "B"}, {"id": "doc"}]
    store.save_plan(plan)
    commands.record_event(store, "api", "start", 0, "x", now=NOW, host="A")
    commands.record_event(store, "api", "note", None, "no host on this one", now=NOW)
    commands.record_event(store, "web", "start", 0, "x", now=NOW, host="B")
    agents = {a["id"]: a for a in commands.snapshot(store, now=NOW)["agents"]}
    assert (agents["api"]["host"], agents["api"]["moved"]) == ("A", True)
    assert (agents["web"]["host"], agents["web"]["moved"]) == ("B", False)
    assert (agents["doc"]["host"], agents["doc"]["moved"]) == (None, False)
    with pytest.raises(ValidationError):
        commands.record_event(store, "api", "note", None, "x", now=NOW, host="bad host")


def test_snapshot_hosts_rows(store):
    commands.register_host(store, _host(), remote=False, via="local", now=NOW)
    later = NOW + timedelta(minutes=5)
    commands.record_event(store, "api", "start", 0, "x", now=later, host="build-arm1")
    snap = commands.snapshot(store, now=later)
    (row,) = snap["hosts"]
    assert row["agents"] == ["api"] and row["lastSeen"] == "2026-12-05T12:05:00.000Z"
    assert "quiet" not in row


def test_import_tasks_keeps_host_and_target(store):
    commands.import_tasks(store, [{"id": "t1", "title": "T", "host": "build-arm1", "target": "linux-aarch64"},
                                  {"id": "t2"}], now=NOW)
    agents = {a["id"]: a for a in store.load_plan()["agents"]}
    assert agents["t1"]["host"] == "build-arm1" and agents["t1"]["target"] == "linux-aarch64"
    assert "host" not in agents["t2"]
    for bad in ({"id": "t3", "target": "Linux AArch64"}, {"id": "t3", "host": "a b"}):
        with pytest.raises(ValidationError):
            commands.import_tasks(store, [bad], now=NOW)
