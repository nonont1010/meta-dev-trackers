"""Wave F: where agents run. Host facts, detected without subprocesses or network.

`detect_host(probe)` is pure: every fact comes through the probe. `LocalProbe`
reads only the files in READ_ALLOW / EXISTS_ALLOW and the sysctl names in
SYSCTL_ALLOW. `DictProbe` replays recorded facts for tests and parity runs.

Never collected: IP or MAC addresses, DMI serials or UUIDs, the machine-id,
usernames, the home path, environment variables beyond the few named below,
and SSH key material. Only table-mapped or short, printable values are kept.
"""

from __future__ import annotations

import json
import os
import platform
import re
import sys
from typing import Mapping, Protocol

from metatrack import mcp as mcp_mod
from metatrack.errors import ValidationError
from metatrack.model import ID_RE

ARCHES = ("x86_64", "i686", "aarch64", "armv7l", "armv6l", "riscv64", "ppc64le", "s390x",
          "loongarch64", "wasm32", "unknown")
KINDS = ("metal", "vm", "container", "wsl", "cloud", "unknown")
OSES = ("linux", "darwin", "windows", "freebsd", "other")
CONTAINERS = ("docker", "podman", "lxc", "kubernetes", "wsl", "other")

_ARCH_ALIASES = {
    "x86_64": "x86_64", "amd64": "x86_64", "x64": "x86_64", "em64t": "x86_64",
    "i386": "i686", "i486": "i686", "i586": "i686", "i686": "i686", "x86": "i686",
    "aarch64": "aarch64", "arm64": "aarch64", "arm64e": "aarch64", "aarch64_be": "aarch64",
    "armv7l": "armv7l", "armv7": "armv7l", "armv7hl": "armv7l", "armhf": "armv7l", "arm": "armv7l",
    "armv6l": "armv6l", "armv6": "armv6l",
    "riscv64": "riscv64",
    "ppc64le": "ppc64le", "ppc64el": "ppc64le",
    "s390x": "s390x",
    "loongarch64": "loongarch64",
    "wasm32": "wasm32",
}

VIRTS = ("kvm", "qemu", "vmware", "virtualbox", "hyperv", "xen", "parallels", "apple",
         "unknown-hypervisor")
VIAS = ("local", "shared-fs", "ssh-tunnel")
_TEXT_FIELDS = ("label", "archRaw", "osName", "kernel", "cpuModel")
_INT_FIELDS = ("cpus", "memMiB")
_ENUMS = {"kind": KINDS, "arch": ARCHES, "os": OSES}
_NULLABLE_ENUMS = {"virt": VIRTS, "container": CONTAINERS}


def validate_host_record(raw: object) -> dict:
    """Keep only known fields, each checked. Unknown keys are dropped. `remote`,
    `via`, and `t` are not taken from the input: the caller sets them."""
    if not isinstance(raw, Mapping):
        raise ValidationError("bad_host", "host must be an object")
    hid = raw.get("id")
    if not isinstance(hid, str) or not ID_RE.match(hid):
        raise ValidationError("bad_id", f"bad host id: {hid!r}")
    out: dict = {"id": hid}
    parent = raw.get("parent")
    if parent is not None:
        if not isinstance(parent, str) or not ID_RE.match(parent):
            raise ValidationError("bad_host", "parent must be a host id or null")
        if parent == hid:
            raise ValidationError("bad_host", "a host cannot be its own parent")
    out["parent"] = parent
    for key, allowed in _ENUMS.items():
        val = raw.get(key, "unknown" if key != "os" else "other")
        if val not in allowed:
            raise ValidationError("bad_host", f"{key} must be one of {', '.join(allowed)}")
        out[key] = val
    for key, allowed in _NULLABLE_ENUMS.items():
        val = raw.get(key)
        if val is not None and val not in allowed:
            raise ValidationError("bad_host", f"{key} must be null or one of {', '.join(allowed)}")
        out[key] = val
    emulated = raw.get("emulated")
    if emulated is not None and not isinstance(emulated, bool):
        raise ValidationError("bad_host", "emulated must be true, false, or null")
    out["emulated"] = emulated
    for key in _INT_FIELDS:
        val = raw.get(key)
        if val is not None and (isinstance(val, bool) or not isinstance(val, int) or not 0 <= val < 2**40):
            raise ValidationError("bad_host", f"{key} must be a non-negative integer or null")
        out[key] = val
    for key in _TEXT_FIELDS:
        val = raw.get(key)
        if val is not None and not isinstance(val, str):
            raise ValidationError("bad_host", f"{key} must be text or null")
        out[key] = _clean(val) or ("" if key in ("label", "archRaw") else None)
    out["mcp"] = mcp_mod.clean_records(raw.get("mcp"))
    return out


READ_ALLOW = frozenset({
    "/etc/os-release",
    "/usr/lib/os-release",
    "/proc/cpuinfo",
    "/proc/meminfo",
    "/proc/1/cgroup",
    "/proc/sys/kernel/osrelease",
    "/sys/class/dmi/id/sys_vendor",
    "/sys/class/dmi/id/product_name",
})
EXISTS_ALLOW = frozenset({"/.dockerenv", "/run/.containerenv"})
ENV_ALLOW = frozenset({
    "TRACKER_HOST", "TRACKER_PARENT_HOST", "KUBERNETES_SERVICE_HOST",
    "PROCESSOR_ARCHITECTURE", "PROCESSOR_ARCHITEW6432",
})
SYSCTL_ALLOW = frozenset({
    "machdep.cpu.brand_string", "hw.memsize", "sysctl.proc_translated", "kern.hv_vmm_present",
})
_SYSCTL_INT = frozenset({"hw.memsize", "sysctl.proc_translated", "kern.hv_vmm_present"})

READ_CAP = 64 * 1024
TEXT_CAP = 128

# (needle in sys_vendor or product_name, case-insensitive) -> virt name. First match wins.
# EC2 Nitro and GCE are KVM underneath; bare-metal EC2 (product "*.metal") is not a VM.
_VIRT_TABLE = (
    ("apple virtualization", "apple"),
    ("virtualbox", "virtualbox"),
    ("innotek", "virtualbox"),
    ("vmware", "vmware"),
    ("parallels", "parallels"),
    ("xen", "xen"),
    ("amazon ec2", "kvm"),
    ("google compute engine", "kvm"),
    ("kvm", "kvm"),
    ("qemu", "qemu"),
    ("microsoft corporation|virtual machine", "hyperv"),
)

# ARM "CPU implementer" 0x41 parts. Unknown parts give cpuModel null.
_ARM_PARTS = {
    "0xd03": "Cortex-A53", "0xd04": "Cortex-A35", "0xd05": "Cortex-A55", "0xd07": "Cortex-A57",
    "0xd08": "Cortex-A72", "0xd09": "Cortex-A73", "0xd0a": "Cortex-A75", "0xd0b": "Cortex-A76",
    "0xd0c": "Neoverse-N1", "0xd0d": "Cortex-A77", "0xd40": "Neoverse-V1", "0xd41": "Cortex-A78",
    "0xd44": "Cortex-X1", "0xd46": "Cortex-A510", "0xd47": "Cortex-A710", "0xd48": "Cortex-X2",
    "0xd49": "Neoverse-N2", "0xd4a": "Neoverse-E1", "0xd4b": "Cortex-A78C", "0xd4d": "Cortex-A715",
    "0xd4e": "Cortex-X3", "0xd4f": "Neoverse-V2", "0xd80": "Cortex-A520", "0xd81": "Cortex-A720",
    "0xd82": "Cortex-X4", "0xd84": "Neoverse-V3", "0xd8e": "Neoverse-N3",
}

# IMAGE_FILE_MACHINE_* from IsWow64Process2.
_WIN_MACHINES = {0x8664: "AMD64", 0x14C: "x86", 0xAA64: "ARM64", 0x1C4: "ARM"}


class Probe(Protocol):
    def system(self) -> str: ...
    def machine(self) -> str: ...
    def hostname(self) -> str: ...
    def kernel(self) -> str: ...
    def read(self, path: str) -> str | None: ...
    def exists(self, path: str) -> bool: ...
    def env(self, name: str) -> str | None: ...
    def cpu_count(self) -> int | None: ...
    def sysctl(self, name: str) -> str | int | None: ...
    def os_version(self) -> str: ...
    def processor(self) -> str: ...
    def native_machine(self) -> str | None: ...


def normalize_arch(raw: str) -> str:
    return _ARCH_ALIASES.get(str(raw or "").strip().lower(), "unknown")


def _clean(value: object) -> str | None:
    """Printable text only, capped. Control characters (terminal escapes) are dropped."""
    if value is None:
        return None
    text = "".join(c for c in str(value) if c.isprintable()).strip()[:TEXT_CAP].strip()
    return text or None


def _os_release(probe: Probe) -> str | None:
    for path in ("/etc/os-release", "/usr/lib/os-release"):
        text = probe.read(path)
        if text is None:
            continue
        for line in text.splitlines():
            if line.startswith("PRETTY_NAME="):
                return _clean(line.split("=", 1)[1].strip().strip("\"'"))
        return None
    return None


def _cpuinfo(text: str | None) -> tuple[str | None, bool]:
    """(cpu model, hypervisor flag) from the first processor block."""
    if not text:
        return None, False
    model = implementer = part = None
    hyper = False
    for line in text.splitlines():
        if not line.strip():
            if model or part:
                break
            continue
        key, _, val = line.partition(":")
        key, val = key.strip().lower(), val.strip()
        if key == "model name" and not model:
            model = val
        elif key == "cpu implementer":
            implementer = val.lower()
        elif key == "cpu part":
            part = val.lower()
        elif key == "flags" and "hypervisor" in val.split():
            hyper = True
    if not model and implementer == "0x41" and part:
        model = _ARM_PARTS.get(part)
    return _clean(model), hyper


def _meminfo(text: str | None) -> int | None:
    for line in (text or "").splitlines():
        if line.startswith("MemTotal:"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                return int(parts[1]) // 1024
    return None


def _virt_from_dmi(vendor: str | None, product: str | None) -> str | None:
    v = (vendor or "").strip().lower()
    p = (product or "").strip().lower()
    if not v and not p:
        return None
    if v.startswith("amazon ec2") and p.endswith(".metal"):
        return None
    hay = f"{v}|{p}"
    for needle, name in _VIRT_TABLE:
        if needle in hay:
            return name
    return None


def _container_linux(probe: Probe) -> str | None:
    if probe.env("KUBERNETES_SERVICE_HOST"):
        return "kubernetes"
    if probe.exists("/run/.containerenv"):
        return "podman"
    if probe.exists("/.dockerenv"):
        return "docker"
    cgroup = (probe.read("/proc/1/cgroup") or "").lower()
    for needle, name in (("kubepods", "kubernetes"), ("libpod", "podman"),
                         ("docker", "docker"), ("lxc", "lxc")):
        if needle in cgroup:
            return name
    return None


def _os_of(system: str) -> str:
    s = (system or "").lower()
    if s in ("linux", "darwin", "windows", "freebsd"):
        return s
    return "other"


def detect_host(probe: Probe) -> dict:
    """Facts about the machine the probe looks at. No id, label, parent, remote,
    via, or time: those come from the caller or the server."""
    os_name = _os_of(probe.system())
    raw = probe.machine() or ""
    emulated: bool | None = False
    cpu_model = None
    mem = None
    virt = None
    container = None
    kind = "metal"
    pretty = None

    if os_name == "linux":
        pretty = _os_release(probe)
        cpu_model, hyper = _cpuinfo(probe.read("/proc/cpuinfo"))
        mem = _meminfo(probe.read("/proc/meminfo"))
        virt = _virt_from_dmi(probe.read("/sys/class/dmi/id/sys_vendor"),
                              probe.read("/sys/class/dmi/id/product_name"))
        if virt is None and hyper:
            virt = "unknown-hypervisor"
        container = _container_linux(probe)
        osrelease = probe.read("/proc/sys/kernel/osrelease") or ""
        wsl = "microsoft" in osrelease.lower() or "wsl" in osrelease.lower()
        if container:
            kind = "container"
        elif wsl:
            kind = "wsl"
        elif virt:
            kind = "vm"
    elif os_name == "darwin":
        ver = _clean(probe.os_version())
        pretty = f"macOS {ver}" if ver else "macOS"
        # The sysctl is missing on Intel Macs, where nothing is translated.
        if probe.sysctl("sysctl.proc_translated") == 1:
            emulated = True
            raw = "arm64"
        brand = probe.sysctl("machdep.cpu.brand_string")
        cpu_model = _clean(brand) if isinstance(brand, str) else None
        memsize = probe.sysctl("hw.memsize")
        mem = memsize // (1024 * 1024) if isinstance(memsize, int) and memsize > 0 else None
        if probe.sysctl("kern.hv_vmm_present") == 1:
            virt = "unknown-hypervisor"
            kind = "vm"
    elif os_name == "windows":
        ver = _clean(probe.os_version())
        pretty = f"Windows {ver}" if ver else "Windows"
        process_arch = probe.env("PROCESSOR_ARCHITECTURE") or raw
        native = probe.native_machine() or probe.env("PROCESSOR_ARCHITEW6432") or process_arch
        raw = native
        emulated = normalize_arch(native) != normalize_arch(process_arch)
        cpu_model = _clean(probe.processor())
    else:
        pretty = _clean(f"{probe.system()} {probe.kernel()}")

    cpus = probe.cpu_count()
    return {
        "kind": kind,
        "arch": normalize_arch(raw),
        "archRaw": _clean(raw) or "",
        "emulated": emulated,
        "os": os_name,
        "osName": pretty,
        "kernel": _clean(probe.kernel()),
        "cpuModel": cpu_model,
        "cpus": cpus if isinstance(cpus, int) and cpus > 0 else None,
        "memMiB": mem,
        "virt": virt,
        "container": container,
    }


def default_host_id(probe: Probe) -> str | None:
    """TRACKER_HOST, else the short hostname when it is a valid id, else None.
    A hostname is never rewritten into an id."""
    env = probe.env("TRACKER_HOST")
    if env:
        return env if ID_RE.match(env) else None
    short = (probe.hostname() or "").split(".", 1)[0]
    return short if ID_RE.match(short) else None


def resolve_host_id(probe: Probe, as_id: str | None = None) -> str:
    if as_id is not None:
        if not ID_RE.match(as_id):
            raise ValidationError("bad_id", f"bad host id: {as_id!r}")
        return as_id
    env = probe.env("TRACKER_HOST")
    if env and not ID_RE.match(env):
        raise ValidationError("bad_id", "TRACKER_HOST is not a valid id")
    found = default_host_id(probe)
    if found is None:
        raise ValidationError("bad_id", "hostname is not a valid id; pass --as ID")
    return found


class LocalProbe:
    """The real machine. Every file read, existence check, env lookup, and
    sysctl is allowlisted and recorded in `self.reads`."""

    def __init__(self, environ: Mapping[str, str] | None = None) -> None:
        self._environ = os.environ if environ is None else environ
        self.reads: list[str] = []

    def system(self) -> str:
        return platform.system()

    def machine(self) -> str:
        return platform.machine()

    def hostname(self) -> str:
        return platform.node()

    def kernel(self) -> str:
        return platform.release()

    def read(self, path: str) -> str | None:
        if path not in READ_ALLOW:
            raise ValueError(f"probe read outside allowlist: {path}")
        self.reads.append(path)
        try:
            with open(path, "rb") as fh:
                return fh.read(READ_CAP).decode("utf-8", "replace")
        except OSError:
            return None

    def exists(self, path: str) -> bool:
        if path not in EXISTS_ALLOW:
            raise ValueError(f"probe stat outside allowlist: {path}")
        self.reads.append(path)
        return os.path.exists(path)

    def env(self, name: str) -> str | None:
        if name not in ENV_ALLOW:
            raise ValueError(f"probe env outside allowlist: {name}")
        return self._environ.get(name)

    def cpu_count(self) -> int | None:
        return os.cpu_count()

    def os_version(self) -> str:
        if sys.platform == "darwin":
            return platform.mac_ver()[0]
        if sys.platform == "win32":
            return platform.win32_ver()[0]
        return ""

    def processor(self) -> str:
        # platform.processor() runs `uname -p` on POSIX; only Windows answers from the env.
        return platform.processor() if sys.platform == "win32" else ""

    def sysctl(self, name: str) -> str | int | None:
        if name not in SYSCTL_ALLOW:
            raise ValueError(f"probe sysctl outside allowlist: {name}")
        if sys.platform != "darwin":
            return None
        try:
            import ctypes

            libc = ctypes.CDLL(None)
            size = ctypes.c_size_t(0)
            key = name.encode()
            if libc.sysctlbyname(key, None, ctypes.byref(size), None, 0) != 0 or size.value > 4096:
                return None
            buf = ctypes.create_string_buffer(size.value)
            if libc.sysctlbyname(key, buf, ctypes.byref(size), None, 0) != 0:
                return None
            data = buf.raw[: size.value]
        except (OSError, AttributeError):
            return None
        if name in _SYSCTL_INT:
            return int.from_bytes(data, sys.byteorder) if len(data) in (4, 8) else None
        return data.split(b"\0", 1)[0].decode("utf-8", "replace")

    def native_machine(self) -> str | None:
        if sys.platform != "win32":
            return None
        try:
            import ctypes
            from ctypes import wintypes

            k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            proc_m, native_m = wintypes.USHORT(), wintypes.USHORT()
            if not k32.IsWow64Process2(k32.GetCurrentProcess(), ctypes.byref(proc_m), ctypes.byref(native_m)):
                return None
            return _WIN_MACHINES.get(native_m.value)
        except (OSError, AttributeError):
            return None


class DictProbe:
    """Recorded facts: {system, machine, hostname, kernel, files:{path:text},
    exists:[path], env:{}, cpus, sysctl:{}, osVersion, processor, nativeMachine}."""

    def __init__(self, data: Mapping) -> None:
        self._d = data

    def system(self) -> str:
        return self._d.get("system", "")

    def machine(self) -> str:
        return self._d.get("machine", "")

    def hostname(self) -> str:
        return self._d.get("hostname", "")

    def kernel(self) -> str:
        return self._d.get("kernel", "")

    def read(self, path: str) -> str | None:
        return (self._d.get("files") or {}).get(path)

    def exists(self, path: str) -> bool:
        return path in (self._d.get("exists") or ())

    def env(self, name: str) -> str | None:
        return (self._d.get("env") or {}).get(name)

    def cpu_count(self) -> int | None:
        return self._d.get("cpus")

    def sysctl(self, name: str) -> str | int | None:
        return (self._d.get("sysctl") or {}).get(name)

    def os_version(self) -> str:
        return self._d.get("osVersion", "")

    def processor(self) -> str:
        return self._d.get("processor", "")

    def native_machine(self) -> str | None:
        return self._d.get("nativeMachine")


# -- scan (opt-in inventory) --------------------------------------------------
# `meta-track host scan` is the only code that runs subprocesses. It lists
# running containers and VMs; it never starts, stops, or execs into anything.

SCAN_TIMEOUT = 5.0
SCAN_CAP = 256
_ARCH_RE = re.compile(r"<type\b[^>]*?\barch=['\"]([A-Za-z0-9_]{1,16})['\"]")


class Runner(Protocol):
    def run(self, argv: list[str], timeout: float) -> tuple[int, str]:
        """Return (exit code, stdout). Raise FileNotFoundError if the binary is
        missing and TimeoutError on timeout."""


class SubprocessRunner:
    """The only place in the package that uses subprocess."""

    def run(self, argv: list[str], timeout: float = SCAN_TIMEOUT) -> tuple[int, str]:
        import subprocess

        try:
            proc = subprocess.run(
                list(argv), shell=False, timeout=timeout, capture_output=True, text=True,
                stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"},
            )
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError(argv[0]) from exc
        return proc.returncode, proc.stdout or ""


class _ScanFail(Exception):
    def __init__(self, code: str) -> None:
        self.code = code


def _call(runner: Runner, argv: list[str]) -> str:
    try:
        rc, out = runner.run(argv, SCAN_TIMEOUT)
    except FileNotFoundError:
        raise
    except TimeoutError:
        raise _ScanFail("timeout") from None
    except OSError:
        raise _ScanFail("exec_failed") from None
    if rc != 0:
        raise _ScanFail(f"exit_{rc}")
    return out if isinstance(out, str) else ""


def _host_id(name: object, runtime: str, cid: object) -> str | None:
    if isinstance(name, str) and ID_RE.match(name):
        return name
    if isinstance(cid, str) and cid:
        cand = f"{runtime}-{cid[:12]}"
        if ID_RE.match(cand):
            return cand
    return None


def _os_arch(platform_text: str) -> tuple[str, str]:
    """`linux` or `linux/arm64` (or a Go template's `&{linux ...}`) to (os, arch)."""
    word = platform_text.strip().strip("&{}").split()[0] if platform_text.strip() else ""
    osn, _, arch = word.partition("/")
    osn = osn.lower()
    return (osn if osn in OSES else "other"), (normalize_arch(arch) if arch else "unknown")


def _container_entry(runtime: str, item: object, parent: str) -> dict | None:
    if not isinstance(item, Mapping):
        raise _ScanFail("bad_output")
    cid = item.get("ID", item.get("Id"))
    names = item.get("Names", item.get("Name"))
    if isinstance(names, list):
        names = names[0] if names else None
    if isinstance(names, str):
        names = names.split(",")[0].lstrip("/")
    return {"id": _host_id(names, runtime, cid), "cid": cid if isinstance(cid, str) else "",
            "parent": parent}


def _scan_containers(runner: Runner, runtime: str, parent: str, errors: list, hosts: list) -> None:
    try:
        if runtime == "docker":
            out = _call(runner, ["docker", "ps", "--format", "{{json .}}"])
            rows = [json.loads(line) for line in out.splitlines() if line.strip()]
        else:
            out = _call(runner, ["podman", "ps", "--format", "json"])
            rows = json.loads(out) if out.strip() else []
            if not isinstance(rows, list):
                raise _ScanFail("bad_output")
        entries = [_container_entry(runtime, r, parent) for r in rows[:SCAN_CAP]]
    except FileNotFoundError:
        return
    except (ValueError, RecursionError):
        errors.append({"tool": runtime, "code": "bad_output"})
        return
    except _ScanFail as exc:
        errors.append({"tool": runtime, "code": exc.code})
        return
    inspect_failed = False
    for entry in entries:
        if entry["id"] is None:
            errors.append({"tool": runtime, "code": "bad_output"})
            continue
        osn, arch = "linux", "unknown"
        if runtime == "docker" and entry["cid"] and not inspect_failed:
            try:
                osn, arch = _os_arch(_call(runner, ["docker", "inspect", "--format",
                                                    "{{.Platform}}", entry["cid"]]))
            except FileNotFoundError:
                inspect_failed = True
            except _ScanFail as exc:
                inspect_failed = True
                errors.append({"tool": runtime, "code": exc.code})
        hosts.append({"id": entry["id"], "parent": parent, "kind": "container",
                      "container": runtime, "os": osn, "arch": arch})


def _scan_virsh(runner: Runner, parent: str, errors: list, hosts: list) -> None:
    try:
        names = [n.strip() for n in _call(runner, ["virsh", "list", "--name"]).splitlines() if n.strip()]
    except FileNotFoundError:
        return
    except _ScanFail as exc:
        errors.append({"tool": "virsh", "code": exc.code})
        return
    failed = False
    for name in names[:SCAN_CAP]:
        if not ID_RE.match(name):
            errors.append({"tool": "virsh", "code": "bad_output"})
            continue
        arch = "unknown"
        if not failed:
            try:
                m = _ARCH_RE.search(_call(runner, ["virsh", "dumpxml", name])[:256 * 1024])
                if m:
                    arch = normalize_arch(m.group(1))
                else:
                    errors.append({"tool": "virsh", "code": "bad_output"})
            except FileNotFoundError:
                failed = True
            except _ScanFail as exc:
                failed = True
                errors.append({"tool": "virsh", "code": exc.code})
        hosts.append({"id": name, "parent": parent, "kind": "vm", "virt": "kvm",
                      "os": "other", "arch": arch})


def scan_host(runner: Runner, *, parent: str, now: object = None) -> dict:
    """List running containers and VMs. Pure apart from the runner; writes nothing."""
    errors: list[dict] = []
    raw: list[dict] = []
    _scan_containers(runner, "docker", parent, errors, raw)
    _scan_containers(runner, "podman", parent, errors, raw)
    _scan_virsh(runner, parent, errors, raw)
    found: list[dict] = []
    seen: set[str] = set()
    for rec in raw:
        try:
            valid = validate_host_record(rec)
        except ValidationError:
            errors.append({"tool": "container" if rec.get("kind") == "container" else "virsh",
                           "code": "bad_output"})
            continue
        if valid["id"] not in seen:
            seen.add(valid["id"])
            found.append(valid)
    return {"hosts": found, "errors": errors}
