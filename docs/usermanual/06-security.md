# Security boundaries

[← Back to Project README](../../README.md) · [Manual](README.md)

## Table of contents

- [Network](#network)
- [Paths](#paths)
- [Input](#input)
- [What is not protected](#what-is-not-protected)

## Network

Default listen address is loopback. `--host` can widen it, and nothing then asks for a password. Do that only on a machine whose other users you trust.

Remote machines do not connect to the server directly. They use `ssh -R`, so SSH carries and authenticates the traffic, and the server still sees only loopback clients. The CLI client refuses a `--url` or `TRACKER_URL` that is not `127.0.0.1`, `::1`, or `localhost` (`bad_url`). `--allow-insecure-url` overrides that, sends data in clear text to an unauthenticated server, and warns on every call. The `X-Tracker-Host` and `X-Tracker-Remote` headers are labels, not authentication: a loopback client could fake them, and it could already write `.tracker/`. A remote scrape sends token counts only, never transcript text. `host scan` is the only command that starts a process (`docker`, `podman`, `virsh`; 5 s timeout, no shell).

MCP discovery reads harness config files only. It never starts, probes or connects to an MCP server. It keeps the server name, transport, command basename and URL host name, and it never reads `args`, `env`, `headers`, full URLs or tokens, because those often hold secrets. A file over 1 MiB is skipped. The dashboard prints server names as text, never as HTML.

Every request must carry a `Host` header that names this tracker: `127.0.0.1`, `localhost`, `::1`, the address given to `--host`, or a name passed with `serve --allow-host NAME`. Anything else gets 403 `bad_host_header`. This stops DNS rebinding, where a web page whose domain later resolves to 127.0.0.1 would otherwise read or write the board. If you bind `--host 0.0.0.0`, add `--allow-host` for each name or address you browse to.

POST bodies over 65536 bytes are rejected with `body_too_large`. Error JSON has `code` and `message` and no traceback.

## Paths

`/files/<rel>` may return a file only when its real path is inside `out/shots`, `out/previews`, or `dist`. `out/notes.txt`, `../.tracker/plan.json`, and a symlink that points outside the jail are 404. The body does not contain the forbidden file.

Agent ids, check names, and phase ids that fail the id pattern are rejected. The tracker does not sanitize `../` into a different filename.

## Input

Markdown is not rendered by the tracker server in this version. The dashboard is a static file. `appUrl` values such as `javascript:` stay in the snapshot and are not used as an `href`. The Pages documentation site sanitizes Markdown with DOMPurify; that is a separate page from the tracker server.

## What is not protected

Anyone who can write the project directory can append events. Anyone who can open a non-loopback port you bound can do the same over HTTP. The lock stops torn plan writes. It is not an authorization system.
