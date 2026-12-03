# Security boundaries

[← Back to Project README](../../README.md) · [Manual](README.md)

## Table of contents

- [Network](#network)
- [Paths](#paths)
- [Input](#input)
- [What is not protected](#what-is-not-protected)

## Network

Default listen address is loopback. `--host` can widen it, and nothing then asks for a password. Do that only on a machine whose other users you trust.

POST bodies over 65536 bytes are rejected with `body_too_large`. Error JSON has `code` and `message` and no traceback.

## Paths

`/files/<rel>` may return a file only when its real path is inside `out/shots`, `out/previews`, or `dist`. `out/notes.txt`, `../.tracker/plan.json`, and a symlink that points outside the jail are 404. The body does not contain the forbidden file.

Agent ids, check names, and phase ids that fail the id pattern are rejected. The tracker does not sanitize `../` into a different filename.

## Input

Markdown is not rendered by the tracker server in this version. The dashboard is a static file. `appUrl` values such as `javascript:` stay in the snapshot and are not used as an `href`. The Pages documentation site sanitizes Markdown with DOMPurify; that is a separate page from the tracker server.

## What is not protected

Anyone who can write the project directory can append events. Anyone who can open a non-loopback port you bound can do the same over HTTP. The lock stops torn plan writes. It is not an authorization system.
