"""TC-SCAN02. Scan failures are reported, never hidden."""

import json
from datetime import datetime, timezone

from metatrack import hosts

NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)


class R:
    def __init__(self, table):
        self.table = table

    def run(self, argv, timeout):
        val = self.table.get(tuple(argv[:2]))
        if val is None:
            raise FileNotFoundError(argv[0])
        if isinstance(val, BaseException):
            raise val
        return val


def scan(table):
    return hosts.scan_host(R(table), parent="box1", now=NOW)


def test_tc_scan02_timeout_and_missing():
    r = scan({("docker", "ps"): TimeoutError()})
    assert r == {"hosts": [], "errors": [{"tool": "docker", "code": "timeout"}]}


def test_nonzero_exit():
    assert scan({("podman", "ps"): (125, "")})["errors"] == [{"tool": "podman", "code": "exit_125"}]


def test_bad_output():
    assert scan({("docker", "ps"): (0, "not json\n")})["errors"] == [{"tool": "docker", "code": "bad_output"}]
    assert scan({("podman", "ps"): (0, '{"a": 1}')})["errors"] == [{"tool": "podman", "code": "bad_output"}]
    assert scan({("docker", "ps"): (0, "[1]\n")})["errors"] == [{"tool": "docker", "code": "bad_output"}]


def test_virsh_failures():
    assert scan({("virsh", "list"): (1, "")})["errors"] == [{"tool": "virsh", "code": "exit_1"}]
    r = scan({("virsh", "list"): (0, "vm1\n"), ("virsh", "dumpxml"): TimeoutError()})
    assert r["errors"] == [{"tool": "virsh", "code": "timeout"}]
    assert r["hosts"][0]["arch"] == "unknown"


def test_inspect_failure_keeps_container_once():
    ps = json.dumps({"ID": "a" * 12, "Names": "a"}) + "\n" + json.dumps({"ID": "b" * 12, "Names": "b"})
    r = scan({("docker", "ps"): (0, ps), ("docker", "inspect"): (1, "")})
    assert [h["id"] for h in r["hosts"]] == ["a", "b"]
    assert r["errors"] == [{"tool": "docker", "code": "exit_1"}]


def test_everything_missing_is_silent():
    assert scan({}) == {"hosts": [], "errors": []}
