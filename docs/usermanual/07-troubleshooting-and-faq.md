# Troubleshooting and FAQ

[← Back to Project README](../../README.md) · [Manual](README.md)

## Table of contents

- [Failures](#failures)
- [FAQ](#faq)

## Failures

The same table as [how-to](../how-to.md#troubleshooting) covers a taken port, a Python without Tk, `bad_id`, `unknown_task`, `cannot_rewind`, and hash drift. It also covers `bad_url` and `not_remote`.

When `scripts/verify.sh` prints `FAIL`, open the `fail.txt` it names. That file is at most 40 lines. Do not start from the full stage log unless those lines are not enough.

## FAQ

**Does `init --force` delete history?** No. It replaces `plan.json` only.

**Why does `set` reject an id that `event` accepts?** `set` is the build-tracker command. Unknown task ids were a hard error there. `event` is the swarm command and allows an unplanned agent.

**Where is the sound studio?** On the web page, and in `meta-track preset`. Playback waits for a click and stays silent when reduced motion is set. The TUI and GUI show the mix line and can list presets. They do not open an audio device.

**Does `meta-track serve --help` start a server?** No. `--help` after a command prints the help and runs nothing. See [running](../running.md) for the free-text exception.

**How do I track an agent on another machine?** Run `serve` on your machine, connect with `ssh -R 4780:127.0.0.1:4780 build-arm1`, then on that machine set `TRACKER_URL=http://127.0.0.1:4780` and use `meta-track` as usual. See [how-to](../how-to.md#track-agents-on-another-machine).

**Which Python should CI use?** 3.11 or newer. GUI tests need Tk. `PYTHON=/usr/bin/python3 scripts/verify.sh` is the command that was green on the authoring machine.
