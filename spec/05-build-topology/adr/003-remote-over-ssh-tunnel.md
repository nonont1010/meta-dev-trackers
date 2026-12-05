# ADR-003: Remote agents report through an SSH reverse tunnel

**Status:** Accepted · **Date:** 2026-12-03

## Context

Agents now run on other machines: ARM build hosts, VMs, containers, and remote dev boxes. They need to show up on one board. The server binds `127.0.0.1` with no auth (ADR-001, `contracts/api.md`). build-tracker's `0.0.0.0` default with no auth is the failure this tracker was built to avoid.

## Options

1. **SSH reverse tunnel plus client mode.** The remote CLI posts to its own `127.0.0.1:4780`, which `ssh -R` forwards to the laptop. No new listener, no new secret, and the transport is encrypted and authenticated by SSH.
2. **Token-authenticated LAN bind.** `serve --host 0.0.0.0 --token-file F`. The token has to be issued, rotated, and kept out of logs and argv. HTTP is clear text unless TLS is added, and TLS in the stdlib means certificate handling.
3. **Sync `.tracker/` by git or rsync.** No server change, but it lags by minutes. Concurrent appends to the same `events/<id>.jsonl` from two machines conflict.
4. **Shared filesystem (NFS, SMB, VM shared folder, bind mount).** Works today for containers and VMs that mount the project. The `O_APPEND` and lock guarantees are weaker on NFS.

## Decision

Option 1 is the remote path. Option 4 is supported, unchanged, for containers and VMs that mount the project (`via: "shared-fs"`). The client refuses non-loopback URLs unless `--allow-insecure-url` is given.

## Consequences

- No new attack surface on the server. The threat model is unchanged: every loopback client is trusted.
- `X-Tracker-Host` and `X-Tracker-Remote` are labels a loopback client could fake. That is acceptable, because a loopback client can already write `.tracker/` directly.
- Every remote machine needs SSH access to the coordinator's machine, or the reverse. CI runners without SSH have to use option 4, or wait for option 2.

## Revisit when

A user needs CI runners or a fleet that cannot hold an SSH session. Then write ADR-004 for option 2 with a token file, `hmac.compare_digest`, a token that never appears in argv, and a mandatory TLS terminator in front.
