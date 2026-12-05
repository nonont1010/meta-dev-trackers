"""TC-HOST07, TC-HOST08. Detection reads only allowlisted paths, runs nothing,
and keeps no addresses, serials, or user names."""

import json
import subprocess
from pathlib import Path

import pytest

from metatrack import hosts
from metatrack.hosts import DictProbe, LocalProbe, detect_host

PROBES = Path(__file__).resolve().parents[1] / "fixtures" / "probes"


def test_tc_host07_local_probe_reads_allowlist_only(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("subprocess started during detection")

    monkeypatch.setattr(subprocess, "Popen", boom)
    monkeypatch.setattr(subprocess, "run", boom)
    probe = LocalProbe(environ={})
    got = detect_host(probe)
    assert got["arch"] in hosts.ARCHES and got["os"] in hosts.OSES and got["kind"] in hosts.KINDS
    assert set(probe.reads) <= hosts.READ_ALLOW | hosts.EXISTS_ALLOW


def test_local_probe_refuses_other_paths():
    probe = LocalProbe(environ={"HOME": "/home/x"})
    for call, arg in ((probe.read, "/etc/machine-id"), (probe.read, "/sys/class/dmi/id/product_serial"),
                      (probe.exists, "/root"), (probe.env, "HOME"), (probe.sysctl, "kern.uuid")):
        with pytest.raises(ValueError):
            call(arg)
    assert probe.reads == []


SECRETS = ["192.168.7.42", "fe80::1c2b:3dff:fe4e:5f60", "52:54:00:12:34:56", "VMW-SERIAL-9F8E7D",
           "4c4c4544-0042-3510-8051-b8c04f4e3232", "alice"]


def test_tc_host08_no_addresses_serials_or_users():
    d = json.loads((PROBES / "graviton-kvm-vm.json").read_text())
    d["hostname"] = "build-arm1"
    d["env"] = {"USER": "alice", "HOME": "/home/alice", "SSH_CONNECTION": "192.168.7.42 5 10.0.0.1 22"}
    d["files"].update({
        "/proc/cpuinfo": d["files"]["/proc/cpuinfo"].replace("CPU revision\t: 1\n",
                                                             "CPU revision\t: 1\nSerial\t: VMW-SERIAL-9F8E7D\n"),
        "/proc/1/cgroup": "0::/user.slice/user-1000.slice/alice\n",
        "/sys/class/dmi/id/product_serial": "VMW-SERIAL-9F8E7D\n",
        "/sys/class/dmi/id/product_uuid": "4c4c4544-0042-3510-8051-b8c04f4e3232\n",
        "/sys/class/net/eth0/address": "52:54:00:12:34:56\n",
        "/etc/machine-id": "4c4c4544004235108051b8c04f4e3232\n",
        "/proc/net/if_inet6": "fe80000000000000 fe80::1c2b:3dff:fe4e:5f60\n",
    })
    text = json.dumps(detect_host(DictProbe(d)))
    for secret in SECRETS + ["4c4c4544004235108051b8c04f4e3232"]:
        assert secret not in text, secret
