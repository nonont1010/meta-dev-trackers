# Wave F: build topology and remote work

Waves A–E keep their signatures. This file adds a host model, a topology view, and a way for agents on other machines to report. It starts after Wave E's `scrape` (step 2) is green. Remote token scraping depends on it.

## Goal

The board answers: **where is each agent and task running?** It shows the machine, whether that machine is bare metal, a VM, or a container, what it is nested in, its CPU architecture and OS, and whether it is local or remote. Agents on other machines appear on the same board as local ones.

## What exists today

None of the three upstream trackers, and none of Waves A–E, has a notion of host. Every event is assumed to come from the machine that holds `.tracker/`. gantt's `targets` is a list of `[id, label]` pairs with no platform meaning. The web server binds `127.0.0.1` with no auth, so a remote agent cannot post to it.

## Data model

### hosts/<hostId>.json

Last write wins, written under the plan lock with `os.replace`, the same as checks.

```json
{
  "id": "build-arm1",
  "label": "Graviton builder",
  "kind": "vm",
  "parent": "aws",
  "arch": "aarch64",
  "archRaw": "arm64",
  "emulated": false,
  "os": "linux",
  "osName": "Ubuntu 26.04.1 LTS",
  "kernel": "7.0.0-44-generic",
  "cpuModel": "Neoverse-V2",
  "cpus": 16,
  "memMiB": 65536,
  "virt": "kvm",
  "container": null,
  "remote": true,
  "via": "ssh-tunnel",
  "t": "2026-12-03T18:00:00.000Z"
}
```

| Field | Values |
|---|---|
| `id` | `ID_RE`. Default is the short hostname when it matches `ID_RE`. Otherwise `--as ID` is required. A hostname is never rewritten into a valid id; that is the existing no-sanitizing rule. |
| `kind` | `metal`, `vm`, `container`, `wsl`, `cloud`, `unknown`. `cloud` is a grouping node with no detection, created with `host add`. |
| `parent` | Another host id, or `null`. It nests containers in VMs and VMs in metal or cloud. |
| `arch` | Normalized: `x86_64`, `i686`, `aarch64`, `armv7l`, `armv6l`, `riscv64`, `ppc64le`, `s390x`, `loongarch64`, `wasm32`, or `unknown`. `amd64` maps to `x86_64` and `arm64` maps to `aarch64`. `archRaw` keeps what the OS said. |
| `emulated` | `true` when the process runs translated: Rosetta 2 on macOS (`sysctl.proc_translated` via `ctypes`), or WoW64/ARM64EC on Windows (`PROCESSOR_ARCHITEW6432`). Otherwise `false`, or `null` when unknown. |
| `os` | `linux`, `darwin`, `windows`, `freebsd`, or `other`. |
| `virt` | Hypervisor name, or `null`. See Detection. |
| `container` | `docker`, `podman`, `lxc`, `kubernetes`, `wsl`, `other`, or `null`. |
| `remote` | `true` when the record arrived over HTTP from another machine (see Remote reporting). Set by the server, never by the client. |
| `via` | `local`, `shared-fs`, or `ssh-tunnel`. Set by the server. |

Fields the tracker **never** collects: IP or MAC addresses, DMI serials or UUIDs, the machine-id, usernames, the home path, environment variables, and SSH key material. TC-HOST08 checks this.

### Where agents and tasks run

- Events gain an optional `host` field. `meta-track event` fills it in, so agents don't pass it. The value is `TRACKER_HOST` when that is set, else the short hostname when it matches `ID_RE`, else nothing. Nothing is cached in `.tracker/`, because a shared `.tracker/` is written by several machines.
- Plan agents gain optional `host` (where it is meant to run) and `target`, a platform tuple such as `linux-aarch64`. Build-tracker tasks imported with `import_tasks` keep `host` and `target` when present.
- An agent's derived `host` is the `host` of its last kept event, or the plan `host` when it has no event with one. A mismatch between the plan's and the event's `host` is shown as `moved`, and is not an error.
- `targets` keep `[id, label]` and gain an optional third element `{arch, os}`. The web target matrix then shows which hosts can serve each target, meaning a matching `arch` and `os`.

### Snapshot

The snapshot gains `hosts`: every host record plus `lastSeen` (the later of the record's `t` and its agents' `lastSeen`) and `agents` (ids). `agents[]` gains `host` and `moved`. Both are part of the hash. `quiet` is **not** in the snapshot, because it depends on the clock and would change the hash with no data change. `topology()` derives it from `serverTime`, and a `cloud` node is never quiet.

`topology(snapshot) -> [node]` is pure, like `lanes`. Each node is `{host, kind, arch, os, remote, quiet, agents:[{id, state, pct}], children:[node]}`. Rules:

- Roots are hosts with no parent, or a parent that is not recorded. The second case is shown with `orphan: true`.
- A cycle in `parent` is broken at the first repeat. That host becomes a root with `cycle: true`. TC-TOPO03 tests this.
- Agents with no host go in one root row with id `unplaced`.
- A host named by an agent's events but never registered is a node with `registered: false` and `kind: "unknown"`.
- A cycle is broken at its smallest id, so the result does not depend on input order. The walk is iterative and has no recursion limit.
- Children are sorted by id, so the tree is stable.

## Detection

`detect_host(probe) -> dict` is pure. `probe` is a small object whose methods read a file, stat a path, read an env var, and return `platform` values. Tests pass a fake probe with recorded files. `LocalProbe` is the real one. Detection never runs a subprocess and never touches the network.

| Fact | Linux | macOS | Windows |
|---|---|---|---|
| arch | `platform.machine()` | `platform.machine()` plus `proc_translated` | `PROCESSOR_ARCHITECTURE` / `PROCESSOR_ARCHITEW6432` |
| OS name | `/etc/os-release` `PRETTY_NAME` | `platform.mac_ver()` | `platform.win32_ver()` |
| CPU | `/proc/cpuinfo` `model name`, or `CPU part` on ARM, mapped through a small table | `sysctl` via `ctypes` (`machdep.cpu.brand_string`) | `platform.processor()` |
| cpus, memory | `os.cpu_count()`, `/proc/meminfo` | `os.cpu_count()`, `hw.memsize` via `ctypes` | `os.cpu_count()`; memory `null` |
| container | `/.dockerenv` → docker; `/run/.containerenv` → podman; `KUBERNETES_SERVICE_HOST` → kubernetes; `/proc/1/environ` is **not** read; `/proc/1/cgroup` path containing `docker`, `libpod`, `lxc`, `kubepods` | none | none |
| VM | `/sys/class/dmi/id/sys_vendor` and `product_name` matched against a table (QEMU, KVM, VMware, VirtualBox, Microsoft Hyper-V, Xen, Amazon EC2, Google Compute Engine, Parallels, Apple Virtualization); `/proc/cpuinfo` `hypervisor` flag gives `unknown-hypervisor` | `kern.hv_vmm_present` via `ctypes` | none (`null`) |
| WSL | `/proc/sys/kernel/osrelease` contains `microsoft` or `WSL` → kind `wsl` | | |

`kind` is `container` when a container is detected, else `wsl`, else `vm` when a hypervisor is detected, else `metal`. A container cannot see its host's kind, so its `parent` comes from `TRACKER_PARENT_HOST` or `--parent`.

### Inventory (opt-in)

`meta-track host scan` is the only command that runs subprocesses. It lists running containers and VMs on this host and registers each as a child, with `kind` set and `arch`/`os` from the runtime:

- `docker ps --format '{{json .}}'` and `docker inspect --format '{{.Platform}}'`
- `podman ps --format json`
- `virsh list --name` and `virsh dumpinfo` arch (`virsh domcapabilities` is not needed)

Each runs with a 5 s timeout, an argv list, no shell, and `LC_ALL=C`. A missing binary is skipped. A failure adds `{tool, code}` to `errors` and is never hidden. Container names that do not match `ID_RE` are registered as `<runtime>-<first 12 of id>`. That is a new id, not a rewritten name, so the no-sanitizing rule holds. `scan` never starts, stops, or execs into anything.

## Remote reporting

Decision in `adr/003-remote-over-ssh-tunnel.md`. Short version: the server stays loopback-only and gets no auth system. Remote agents reach it through an SSH reverse tunnel, and `meta-track` gains a client mode that posts to the existing HTTP routes.

```
laptop$ meta-track serve                                     # 127.0.0.1:4780, as today
laptop$ ssh -R 4780:127.0.0.1:4780 build-arm1                # remote 127.0.0.1:4780 -> laptop
build-arm1$ export TRACKER_URL=http://127.0.0.1:4780
build-arm1$ meta-track host register                         # detected facts, posted
build-arm1$ meta-track event api start "cross build"         # posted, host=build-arm1
build-arm1$ meta-track scrape                                # Wave E: parses here, posts counts
```

- `TRACKER_URL` (or `--url`) switches the CLI to client mode. Every mutating command posts the same JSON it already accepts on `/api/<cmd>`. Read commands use `GET /api/state`. The client uses `urllib` only.
- The client refuses a `TRACKER_URL` whose host is not `127.0.0.1`, `::1`, or `localhost`, with `bad_url`. Pointing it at a LAN address would send work data in clear text to an unauthenticated server. `--allow-insecure-url` exists for a trusted lab, and the CLI prints a warning on every call.
- The server cannot tell a tunnelled client from a local one, because both connect from loopback. So the client sends `X-Tracker-Host: <hostId>` and `X-Tracker-Remote: 1`. The server records `remote: true, via: "ssh-tunnel"` from that header. This is a label, not authentication. The threat model already trusts every loopback client, and the ADR says so.
- New route: `POST /api/host` with `{host}`, which calls `register_host`. Same-origin rules apply, and `previewOrigins` does not apply.
- Containers and VMs that mount the project directory write `.tracker/` directly (`via: "shared-fs"`) and need no tunnel. `TRACKER_PARENT_HOST` nests them.
- **Remote sessions:** the transcript stays on the remote host. `meta-track scrape` runs there, in client mode, and posts token samples only. `sessions --here` on the remote lists that machine's sessions. Claude Code cloud sessions (claude.ai/code) have no local transcript and stay out.

## Commands

```python
def detect_host(probe: Probe) -> dict: ...
def normalize_arch(raw: str) -> str: ...
def register_host(store: Store, host: dict, *, remote: bool, via: str, now: datetime) -> dict: ...
def add_host(store: Store, host_id: str, kind: str, *, parent: str | None, label: str, now: datetime) -> dict: ...
def remove_host(store: Store, host_id: str, *, now: datetime) -> dict: ...   # children keep parent -> orphan
def scan_host(runner: Runner, *, parent: str, now: datetime) -> dict: ...   # {hosts, errors}
def topology(snapshot: dict) -> list[dict]: ...
```

`register_host` validates every field against the table above. An unknown key is dropped. A bad enum is `ValidationError` `bad_host`. A `parent` equal to `id` is `bad_host`.

Bindings:

| id | tui | gui |
|---|---|---|
| `topology` | `H` | tab `hosts` |

## CLI

```
meta-track host                         # this machine's detected facts (no write)
meta-track host register [--as ID] [--parent ID] [--label TEXT]
meta-track host add ID --kind cloud|metal|vm|container [--parent ID] [--label TEXT]
meta-track host rm ID
meta-track host scan [--parent ID]
meta-track hosts [--tree] [--json]      # topology from the snapshot
meta-track --url URL <any command>      # client mode; TRACKER_URL also works
```

## Surfaces

- **Web:** a Hosts panel draws the tree, one row per host, with an arch badge (`x86_64`, `aarch64`, …), a kind icon, `remote`, and `quiet`. Agent chips show state colours. The target matrix gains host columns.
- **TUI:** `H` toggles a tree view built from `topology()`, indented by two spaces per level.
- **GUI:** a `hosts` tab with a `ttk.Treeview`.
- **CLI:** `hosts --tree` prints the same tree. `show` gains a `host` column.

## Still out

| Feature | Reason |
|---|---|
| Authenticated non-loopback server | Needs a token or mTLS design and a threat-model change. ADR-003 lists it as the revisit trigger. |
| Discovering remote hosts by scanning the network or `~/.ssh/config` | Hosts register themselves. Nothing walks the network. |
| Live CPU, RAM, or load metrics | This is topology, not monitoring. |
| Kubernetes pod and node graph | `kubernetes` is detected inside a pod. Querying the cluster API is out. |
| Claude Code cloud and remote-control sessions | No local transcript. |
| Running commands on remote hosts | The tracker records; it never acts. |

## Tests

| ID | Scenario | Expected | Tier |
|---|---|---|---|
| TC-HOST01 | fake probes: Ubuntu metal x86_64, Graviton KVM VM, Docker on arm64, WSL2, macOS arm64 under Rosetta, Windows ARM64 x64-emulated | `kind`, `arch`, `virt`, `container`, and `emulated` match a table | unit |
| TC-HOST02 | `normalize_arch` on `amd64 AMD64 x86_64 arm64 ARM64 aarch64 armv7l i386 i686 riscv64 ppc64le s390x weird` | normalized table; `weird` → `unknown` | unit |
| TC-HOST03 | hostname `My Laptop.local`, no `--as` | `bad_id`, nothing written | unit |
| TC-HOST04 | register, then register again with a changed `cpus` | one file, last write wins, hash changes | unit |
| TC-HOST05 | `parent == id`, unknown `kind`, an extra key `ip` | `bad_host`, `bad_host`, `ip` dropped | unit |
| TC-HOST06 | an event from host A after the plan says B | agent `host` A, `moved` true | unit |
| TC-HOST07 | `detect_host` with `LocalProbe` | the recorded reads are a subset of an allowlist of paths; no subprocess (`subprocess.Popen` patched to fail) | security |
| TC-HOST08 | a fake probe whose files hold an IP, a MAC, a DMI serial, and a username | none appear in the host record or the snapshot | security |
| TC-TOPO01 | metal → vm → 2 containers, agents on each, one unplaced | tree shape; `unplaced` root | unit |
| TC-TOPO02 | a container whose parent is not registered | root with `orphan: true` | unit |
| TC-TOPO03 | A→B→A parent cycle | no recursion error; one root with `cycle: true` | torture |
| TC-TOPO04 | 2000 hosts, 10 levels | `topology` under 50 ms | perf |
| TC-SCAN01 | fake runner with docker JSON for 3 containers (one bad name), virsh with 1 VM | 4 hosts with the right parent; bad name registered as `docker-<12>` | unit |
| TC-SCAN02 | runner times out on `docker`, `virsh` missing | `errors` has `{tool:"docker", code:"timeout"}`; virsh skipped silently | torture |
| TC-REM01 | client mode posts `event` to a test server on an ephemeral port | the server's jsonl has the event with `host`; the client wrote no local files | integration |
| TC-REM02 | `TRACKER_URL=http://10.0.0.8:4780` | `bad_url`, no request sent | security |
| TC-REM03 | `X-Tracker-Remote: 1` | host record `remote: true, via: "ssh-tunnel"`; a client-supplied `remote` in the body is ignored | security |
| TC-REM04 | client-mode `scrape` with a fixture transcript | the server has token samples; no transcript text in any request body (captured) | security |
| TC-P06 | CLI `host register` locally vs posted over HTTP with the same fake probe and `TRACKER_NOW` | same snapshot hash except `remote` and `via` | integration |

## Files (when Wave F runs)

- `src/metatrack/hosts.py`: new. Holds `Probe`, `LocalProbe`, `detect_host`, `normalize_arch`, the host commands, and `scan_host` with an injectable `Runner`.
- `src/metatrack/client.py`: new. The `urllib` client, URL guard, and headers.
- `src/metatrack/model.py`: `topology`, agent `host` and `moved`, and the `hosts` snapshot key.
- `store.py`: `write_host`, `read_hosts`, `delete_host`.
- `cli.py`, `tui.py`, `gui.py`, `web.py`, `bindings.py`, `resources/index.html`: the surface additions above.
- Tests: `tests/unit/test_hosts.py`, `test_topology.py`, `test_scan.py`; `tests/security/test_host_privacy.py`, `test_client_url.py`; `tests/integration/test_remote_client.py`, `test_host_parity.py`; `tests/torture/test_topology_cycles.py`, `test_scan_failures.py`; `tests/perf/test_topology.py`.
- `tests/fixtures/probes/<case>.json`: one `DictProbe` recording per TC-HOST01 case (file texts by path, env, sysctl values, platform strings).
- Docs: `data-model.md`, `contracts/api.md`, `docs/running.md`, and a new `docs/how-to.md` section, "Track agents on another machine".

## Order

1. `normalize_arch`, `detect_host`, and probes (TC-HOST01–03, 07, 08). Pure. Built, plus the read-only `meta-track host`. Decisions made while building:
   - The probe interface is `system, machine, hostname, kernel, read, exists, env, cpu_count, sysctl, os_version, processor, native_machine`. `LocalProbe` raises on any path, env name, or sysctl outside `READ_ALLOW`, `EXISTS_ALLOW`, `ENV_ALLOW`, `SYSCTL_ALLOW`, and records each read. `DictProbe` replays a recording.
   - `platform.processor()` is called only on Windows, because on POSIX it runs `uname -p`.
   - Files are read up to 64 KiB. Text fields keep printable characters only, capped at 128.
   - Amazon EC2 and Google Compute Engine map to `kvm`. EC2 with a `*.metal` product is bare metal.
   - `arch` is the machine's native arch. Under Rosetta it is `aarch64` with `archRaw` `arm64` and `emulated: true`. On Windows, `IsWow64Process2` (then `PROCESSOR_ARCHITEW6432`) gives the native arch. On Intel Macs the Rosetta sysctl is missing, which means not translated.
   - Containers are checked in this order: `KUBERNETES_SERVICE_HOST`, `/run/.containerenv`, `/.dockerenv`, then `/proc/1/cgroup` (`kubepods`, `libpod`, `docker`, `lxc`). With cgroup v2 (`0::/`) and no marker file, a container is not detected.
   - `resolve_host_id(probe, as_id)` order: `--as`, then `TRACKER_HOST`, then the short hostname (the part before the first `.`). An invalid value at any step is `bad_id`.
2. Host store, commands, agent `host` and `moved`, and `topology` (TC-HOST04–06, TC-TOPO01–04). Built, together with the CLI `host register|add|rm` and `hosts [--tree]`. Decisions made while building:
   - The host commands live in `commands.py`, the same as every other command. `hosts.validate_host_record` checks the fields. `virt` is limited to `kvm, qemu, vmware, virtualbox, hyperv, xen, parallels, apple, unknown-hypervisor`. A body's `remote`, `via`, and `t` are always replaced by the server's values.
   - `register_host` keeps the old `label` when the new record has none, and the old `parent` when the new record has no `parent` key. `add_host` on an existing record keeps its detected facts and changes only `kind`, `parent`, and `label`.
   - `register_local_host` sets `via: "shared-fs"` when a parent is given (`--parent` or `TRACKER_PARENT_HOST`) and the detected kind is `container`, `vm`, or `wsl`. Otherwise it sets `local`.
   - `event` and `set` stamp `host` from the CLI. `POST /api/event` and `POST /api/set` take an optional `host` in the body, so CLI and HTTP still give equal hashes. Step 3's `X-Tracker-Host` header fills it for client mode.
   - Imported tasks keep `host` (an id) and `target` (`^[a-z0-9]{1,16}-[a-z0-9_]{1,16}$`, error `bad_target`).
   - Files in `.tracker/hosts/` whose `id` does not match the file name are ignored.
3. Client mode and `/api/host` (TC-REM01–03, TC-P06). Built. Decisions made while building:
   - `POST /api/host` takes `{host}`. `remote` and `via` come only from the `X-Tracker-Remote` header (`ssh-tunnel`), never from the body.
   - `POST /api/event` and `POST /api/set` use `X-Tracker-Host` when the body has no `host`.
   - Client mode uses `urllib` with no proxy and no redirects (a redirect is `bad_url`). A response is capped at 64 MiB. `--allow-insecure-url` warns on every call.
   - Commands that need the local machine give `not_remote`: `init`, `plan`, `serve`, `tui`, `gui`, `docs`, `preset`, `recordings`. `sessions` lists this machine's sessions and sends nothing.
4. `host scan` (TC-SCAN01–02). Built (library and `commands.scan_host`; CLI wiring separate). Decisions made while building:
   - `Runner.run(argv, timeout) -> (code, stdout)` raises `FileNotFoundError` (skipped) or `TimeoutError`. `SubprocessRunner` is the only code that imports `subprocess`.
   - `hosts.scan_host` writes nothing; `commands.scan_host` registers each result with `via: "local"` and defaults the parent to the local host id.
   - docker gives os (and arch when `os/arch` is returned) from `inspect {{.Platform}}`; podman gives no arch. A VM's arch comes from the `<type arch=...>` in `virsh dumpxml`, read with a regex, not an XML parser. VMs get `virt: "kvm"`.
   - A failed `inspect` or `dumpxml` is reported once and the host is still registered with `arch: "unknown"`. Rows with unusable ids add `bad_output`. At most 256 rows per tool.
5. Remote `scrape` (TC-REM04). Built. Decisions made while building:
   - `scrape` was split into `read_counts` (client side, reads the transcript) and `accept_samples` (server side). Both keep the manual and unchanged rules.
   - The client asks `GET /api/scrape/links` for the linked agents, parses on the remote machine, and posts only counts to `POST /api/scrape/samples`.
   - A post holds at most 1000 samples. Each sample is checked: a bad one is `bad_sample`. An agent not in the plan is skipped as `unknown_agent`.
6. Surfaces and docs. Full `scripts/verify.sh`. Built. Decisions made while building:
   - TUI key `H` shows the host tree. The GUI `topology` button opens a window with a `ttk.Treeview`. The web page has a Hosts panel (`id="hosts"`). `show` has a host column after the state.
   - The `topology` binding is a GUI button, not a tab.
   - Docs: `running.md`, `how-to.md`, `architecture.md`, `TESTING.md`, the user manual, and the contract and data model were updated.
