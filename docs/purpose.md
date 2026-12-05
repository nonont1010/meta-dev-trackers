# Purpose

[← Docs](README.md)

## Table of contents

- [Problem](#problem)
- [What this is](#what-this-is)
- [Threat model](#threat-model)
- [Provenance](#provenance)

## Problem

Three local trackers already record parallel agent work, and they do not agree:

| Tracker | What it stores | Surfaces |
|---|---|---|
| swarm-tracker | `.tracker/` event log, plan, checks | CLI and web |
| build-tracker | locked `status.json` task list | CLI and web on all interfaces |
| gantt-swarm-tracker | the swarm tree plus tokens and phases | CLI and web |

None of them has a TUI or a desktop window. A comment typed on one dashboard is not a command the others can run.

## What this is

`metatrack` is one Python standard-library package. CLI, TUI, GUI, and the loopback web page call the same functions in `commands` and render one snapshot. The on-disk layout stays compatible with a swarm or gantt `.tracker/` directory. A build-tracker task file is imported; it is not the live store.

Version in this tree: `0.1.0` (`src/metatrack/__init__.py`).

The web page plays the sound studio after a gesture, opens the project book, draws phase lanes, and accepts sidekick comments. Wave G adds studio recording without new binaries (audio, state frames, optional page snapshots; see `spec/06-recording/spec.md`). MP4 video and palette switching stay out. See `spec/03-unified-tracker/08-studio-book-sidekick.md`.

## Threat model

The web server has no authentication. The default bind is `127.0.0.1:4780`. Binding any other host requires `--host`. Treat a non-loopback bind as a public writer for the project tree.

Identifiers that contain `../` are rejected. They are not rewritten into a safer filename. Files served from `/files/` must resolve inside `<root>/out/shots`, `<root>/out/previews`, or `<root>/dist`. Anything else, including a symlink that leaves those directories, is a 404.

Event logs are append-only. Plan, check, and token files are replaced atomically under a lock. A crash before replace leaves the previous file. A corrupt `plan.json` is not overwritten.

Token dollar figures use the illustrative rate table copied from gantt-swarm-tracker. They are not an invoice.

## Provenance

Alignment targets, recorded in [input/README.md](../input/README.md):

- swarm-tracker `46ab9b8`
- build-tracker `371bda2`
- gantt-swarm-tracker `dda6861`
