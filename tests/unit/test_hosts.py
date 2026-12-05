"""TC-HOST01..03. Host detection from recorded probes, arch names, host ids."""

import json
from pathlib import Path

import pytest

from metatrack import hosts
from metatrack.errors import ValidationError
from metatrack.hosts import DictProbe, detect_host, normalize_arch

PROBES = Path(__file__).resolve().parents[1] / "fixtures" / "probes"


def probe(name):
    return DictProbe(json.loads((PROBES / f"{name}.json").read_text()))


# case: (kind, arch, os, virt, container, emulated, cpuModel, cpus, memMiB)
EXPECTED = {
    "ubuntu-metal-x86_64": ("metal", "x86_64", "linux", None, None, False, "Intel(R) Core(TM) i9-14900K", 24, 64000),
    "graviton-kvm-vm": ("vm", "aarch64", "linux", "kvm", None, False, "Neoverse-V2", 16, 65536),
    "docker-arm64": ("container", "aarch64", "linux", None, "docker", False, None, 8, 7859),
    "wsl2": ("wsl", "x86_64", "linux", "unknown-hypervisor", None, False, "AMD Ryzen 9 7950X", 12, 15625),
    "macos-rosetta": ("metal", "aarch64", "darwin", None, None, True, "Apple M4 Pro", 12, 49152),
    "windows-arm64-x64": ("metal", "aarch64", "windows", None, None, True,
                          "ARMv8 (64-bit) Family 8 Model 1 Revision 201, Qualcomm Technologies Inc", 12, None),
}


@pytest.mark.parametrize("case", sorted(EXPECTED))
def test_tc_host01_detect(case):
    got = detect_host(probe(case))
    kind, arch, os_, virt, container, emulated, cpu, cpus, mem = EXPECTED[case]
    assert (got["kind"], got["arch"], got["os"], got["virt"], got["container"], got["emulated"]) == \
        (kind, arch, os_, virt, container, emulated)
    assert (got["cpuModel"], got["cpus"], got["memMiB"]) == (cpu, cpus, mem)
    assert set(got) == {"kind", "arch", "archRaw", "emulated", "os", "osName", "kernel", "cpuModel",
                        "cpus", "memMiB", "virt", "container"}


def test_detect_details():
    assert detect_host(probe("graviton-kvm-vm"))["osName"] == "Ubuntu 24.04 LTS"
    assert detect_host(probe("macos-rosetta"))["archRaw"] == "arm64"
    assert detect_host(probe("macos-rosetta"))["osName"] == "macOS 26.1"
    assert detect_host(probe("windows-arm64-x64"))["archRaw"] == "ARM64"
    assert detect_host(probe("ubuntu-metal-x86_64"))["archRaw"] == "x86_64"


def test_bare_metal_ec2_is_not_a_vm():
    d = json.loads((PROBES / "graviton-kvm-vm.json").read_text())
    d["files"]["/sys/class/dmi/id/product_name"] = "c8g.metal\n"
    got = detect_host(DictProbe(d))
    assert got["kind"] == "metal" and got["virt"] is None


@pytest.mark.parametrize("vendor,product,virt", [
    ("QEMU", "Standard PC (Q35 + ICH9, 2009)", "qemu"),
    ("innotek GmbH", "VirtualBox", "virtualbox"),
    ("VMware, Inc.", "VMware20,1", "vmware"),
    ("Microsoft Corporation", "Virtual Machine", "hyperv"),
    ("Microsoft Corporation", "Surface Laptop 7", None),
    ("Xen", "HVM domU", "xen"),
    ("Google", "Google Compute Engine", "kvm"),
    ("Parallels International GmbH.", "Parallels ARM Virtual Machine", "parallels"),
    ("Apple Inc.", "Apple Virtualization Generic Platform", "apple"),
])
def test_virt_table(vendor, product, virt):
    d = json.loads((PROBES / "ubuntu-metal-x86_64.json").read_text())
    d["files"]["/sys/class/dmi/id/sys_vendor"] = vendor + "\n"
    d["files"]["/sys/class/dmi/id/product_name"] = product + "\n"
    got = detect_host(DictProbe(d))
    assert got["virt"] == virt and got["kind"] == ("vm" if virt else "metal")


@pytest.mark.parametrize("files,env,exists,container", [
    ({"/proc/1/cgroup": "0::/kubepods/besteffort/pod1\n"}, {}, [], "kubernetes"),
    ({}, {"KUBERNETES_SERVICE_HOST": "10.0.0.1"}, [], "kubernetes"),
    ({}, {}, ["/run/.containerenv"], "podman"),
    ({"/proc/1/cgroup": "1:name=systemd:/lxc/c1\n"}, {}, [], "lxc"),
    ({"/proc/1/cgroup": "12:pids:/docker/abc\n"}, {}, [], "docker"),
])
def test_container_signals(files, env, exists, container):
    d = json.loads((PROBES / "ubuntu-metal-x86_64.json").read_text())
    d["files"].update(files)
    d["env"] = env
    d["exists"] = exists
    got = detect_host(DictProbe(d))
    assert got["container"] == container and got["kind"] == "container"


def test_text_fields_drop_control_characters():
    d = json.loads((PROBES / "ubuntu-metal-x86_64.json").read_text())
    d["files"]["/etc/os-release"] = 'PRETTY_NAME="Evil\x1b]0;pwned\x07 OS' + "x" * 500 + '"\n'
    got = detect_host(DictProbe(d))
    assert "\x1b" not in got["osName"] and "\x07" not in got["osName"]
    assert len(got["osName"]) <= hosts.TEXT_CAP


def test_empty_probe_is_unknown_not_an_error():
    got = detect_host(DictProbe({}))
    assert got["os"] == "other" and got["arch"] == "unknown" and got["cpus"] is None


def test_tc_host02_normalize_arch():
    raw = "amd64 AMD64 x86_64 arm64 ARM64 aarch64 armv7l i386 i686 riscv64 ppc64le s390x weird".split()
    assert [normalize_arch(r) for r in raw] == [
        "x86_64", "x86_64", "x86_64", "aarch64", "aarch64", "aarch64", "armv7l", "i686", "i686",
        "riscv64", "ppc64le", "s390x", "unknown"]
    assert normalize_arch("") == "unknown" and normalize_arch(None) == "unknown"
    assert set(hosts._ARCH_ALIASES.values()) <= set(hosts.ARCHES)


def test_tc_host03_hostname_is_never_rewritten():
    p = DictProbe({"hostname": "My Laptop.local"})
    assert hosts.default_host_id(p) is None
    with pytest.raises(ValidationError) as e:
        hosts.resolve_host_id(p)
    assert e.value.code == "bad_id"
    assert hosts.resolve_host_id(p, "laptop") == "laptop"
    with pytest.raises(ValidationError):
        hosts.resolve_host_id(p, "my laptop")


def test_host_id_sources():
    assert hosts.resolve_host_id(DictProbe({"hostname": "om-box.local"})) == "om-box"
    assert hosts.resolve_host_id(DictProbe({"hostname": "x", "env": {"TRACKER_HOST": "ci-7"}})) == "ci-7"
    with pytest.raises(ValidationError):
        hosts.resolve_host_id(DictProbe({"hostname": "ok", "env": {"TRACKER_HOST": "bad id"}}))
