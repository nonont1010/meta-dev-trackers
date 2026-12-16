# metatrack

![metatrack](docs/assets/logo.svg)

One tracker for parallel work. A CLI, a TUI, a Tk window, and a loopback web page call the same commands and write one `.tracker/` directory.

The web page has no login and binds to `127.0.0.1:4780` unless you pass `--host`.

**Version 0.2.0.** The web page has a sound studio, a project book, phase lanes, and a sidekick dock labeled Tell the agents. Studio recording (audio, state frames, optional page snapshots) is Wave G, with no new binaries. MP4 video and theme switching stay out.

## Quickstart

```bash
git clone https://github.com/nonont1010/meta-dev-trackers.git
cd meta-dev-trackers
export PYTHON=/usr/bin/python3
bin/meta-track --help
bin/meta-track --root /path/to/project init "Demo"
bin/meta-track --root /path/to/project api start "reading the contract"
bin/meta-track --root /path/to/project show
```

`show` prints `api running api reading the contract`.

To get a `meta-track` command on your `PATH`, run `uv tool install .` in the checkout. See [running](docs/running.md#install).

Verify the checkout:

```bash
PYTHON=/usr/bin/python3 scripts/verify.sh
```

A good run prints `PASS <n>/<n> <seconds>s`.

## Surfaces

| Surface | Command | Notes |
|---|---|---|
| CLI | `bin/meta-track` | argv, aliases, exit codes |
| TUI | `bin/meta-track tui` | `j`/`k`, `?`, `q` |
| GUI | `bin/meta-track gui` | Tk. Use a Python that imports tkinter |
| Web | `bin/meta-track serve` | `http://127.0.0.1:4780/` |

Agents on other machines report through `ssh -R` and `meta-track --url`, and `meta-track hosts --tree` shows where each one runs. See [how-to](docs/how-to.md#track-agents-on-another-machine).

`meta-track mcp` lists the MCP servers that eight harnesses have configured on this machine, and the board shows which ones each agent used. It reads config files only; it never starts a server and never reads args, env, headers or URLs. See [how-to](docs/how-to.md#see-which-mcp-servers-agents-use).

## Docs

Browse the site from a checkout at [docs/index.html](docs/index.html), or on GitHub Pages at <https://nonont1010.github.io/meta-dev-trackers/>.

| Guide | What it answers |
|---|---|
| [Purpose](docs/purpose.md) | Why one tracker, and the trust boundary |
| [Architecture](docs/architecture.md) | Modules, snapshot hash, on-disk layout |
| [Running](docs/running.md) | Commands, environment, exit codes |
| [How-to](docs/how-to.md) | Recipes that were run against this tree |
| [User manual](docs/usermanual/README.md) | Chapter by chapter |
| [Testing](docs/TESTING.md) | The verify gate |
| [Evidence](docs/EVIDENCE.md) | The gate output recorded for this publish |

## Layout

| Path | What |
|---|---|
| `src/metatrack/` | Library and adapters |
| `tests/` | smoke through security |
| `scripts/verify.sh` | One-line gate |
| `docs/` | Guides and the Pages site |
| `spec/05-build-topology/` | Wave F, hosts and remote work |
| `spec/06-recording/` | Wave G, studio recording |
| `spec/07-mcp-awareness/` | Wave H, MCP servers per harness |
| `spec/03-unified-tracker/` | The implementation contract |
| `assets/logo.svg` | Square mark |

## License

[MIT](LICENSE)
