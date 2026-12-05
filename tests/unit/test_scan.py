"""TC-SCAN01. host scan with a fake runner."""

import json
from datetime import datetime, timezone

import pytest

from metatrack import commands, hosts
from metatrack.errors import ValidationError
from metatrack.store import Store

NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
CID = "0123456789abcdef0123456789abcdef"


class FakeRunner:
    def __init__(self, table):
        self.table = table
        self.calls = []

    def run(self, argv, timeout):
        self.calls.append(argv)
        for key, val in self.table.items():
            if argv[: len(key)] == list(key):
                if isinstance(val, BaseException):
                    raise val
                return val
        raise FileNotFoundError(argv[0])


def docker_ps():
    rows = [{"ID": "aaaaaaaaaaaa1", "Names": "web"}, {"ID": "bbbbbbbbbbbb2", "Names": "db-1"},
            {"ID": CID, "Names": "bad name!"}]
    return "\n".join(json.dumps(r) for r in rows) + "\n"


TABLE = {
    ("docker", "ps"): (0, docker_ps()),
    ("docker", "inspect"): (0, "linux/arm64\n"),
    ("virsh", "list"): (0, "vm1\n\n"),
    ("virsh", "dumpxml"): (0, "<domain><os><type arch='x86_64' machine='pc'>hvm</type></os></domain>"),
}


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path)
    commands.init_project(s, "P", force=True, now=NOW)
    return s


def test_tc_scan01_pure(store):
    r = hosts.scan_host(FakeRunner(TABLE), parent="box1", now=NOW)
    assert r["errors"] == []
    assert [h["id"] for h in r["hosts"]] == ["web", "db-1", "docker-" + CID[:12], "vm1"]
    assert all(h["parent"] == "box1" for h in r["hosts"])
    vm = r["hosts"][-1]
    assert (vm["kind"], vm["virt"], vm["arch"]) == ("vm", "kvm", "x86_64")
    assert r["hosts"][0]["arch"] == "aarch64" and r["hosts"][0]["container"] == "docker"
    assert not (store.root / ".tracker" / "hosts").exists() or not list((store.root / ".tracker" / "hosts").iterdir())


def test_tc_scan01_command_registers(store):
    out = commands.scan_host(store, parent="box1", runner=FakeRunner(TABLE), now=NOW)
    assert out["hosts"] == ["web", "db-1", "docker-" + CID[:12], "vm1"]
    assert out["errors"] == [] and out["snapshotHash"]
    stored = {h["id"]: h for h in store.read_hosts()}
    assert set(out["hosts"]) <= set(stored)
    assert stored["vm1"]["parent"] == "box1" and stored["vm1"]["via"] == "local"


def test_podman_json_array():
    table = {("podman", "ps"): (0, json.dumps([{"Id": CID, "Names": ["pod one"]}, {"Id": "x" * 12, "Names": ["ok"]}]))}
    r = hosts.scan_host(FakeRunner(table), parent="box1", now=NOW)
    assert [(h["id"], h["container"]) for h in r["hosts"]] == [("podman-" + CID[:12], "podman"), ("ok", "podman")]


def test_default_parent_missing(store, monkeypatch):
    monkeypatch.setattr(commands, "local_host_id", lambda *a, **k: None)
    with pytest.raises(ValidationError) as e:
        commands.scan_host(store, runner=FakeRunner({}), now=NOW)
    assert e.value.code == "bad_host"
