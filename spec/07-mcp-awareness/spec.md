# Wave H: MCP awareness

Waves A–G keep their signatures. This wave makes the tracker aware of the MCP servers that agents can call: which servers each harness has configured on a host, and which ones an agent actually used.

## Why

An agent's MCP servers decide what it can touch: a browser, a database, a chat channel, another repository. The board shows hosts and agents, but not what an agent can reach. When two agents share a server, or one agent uses a server that writes outside the project, the coordinator should see it.

## What is read, and what never is

The tracker reads harness config files. It never starts, probes or connects to an MCP server, and it runs no process.

For each server it records only:

| Field | Meaning |
|---|---|
| `harness` | `claude`, `antigravity`, `gemini`, `cursor`, `codex`, `grok`, `pi`, or `opencode`. |
| `scope` | `user` (home config), `local` (Claude's per-project entry in its user config), or `project` (a file in the project root). |
| `source` | The file, shown as `~/…` under the home or `./…` under the root. Never an absolute path. |
| `name` | The server's key, with control characters removed and cut to 128 characters. |
| `transport` | `stdio`, `http`, `sse`, or `unknown`. |
| `command` | The basename of a stdio server's command, cut to 64 characters, or `null`. |
| `urlHost` | The host name of an HTTP or SSE server's URL, or `null`. No scheme, port, path, query or user info. |
| `enabled` | `false` when the config marks the server disabled; otherwise `true`. |

`args`, `env`, `environment`, `headers`, `cwd`, tokens, full URLs and any other key are never read into a record. They often hold secrets.

## Where each harness keeps its servers

`HOME` comes from the environment. `TRACKER_MCP_HOME` replaces it for every user-scope path below, so tests never read the real home. Config dirs that the env names (`CLAUDE_CONFIG_DIR`, `CODEX_HOME`, `XDG_CONFIG_HOME`) are honored.

| Harness | User scope | Project scope | Servers key | Format |
|---|---|---|---|---|
| claude | `~/.claude.json`, and `.claude.json` in each Claude home (`CLAUDE_CONFIG_DIR`, `~/.claude-*`); `projects[<root>].mcpServers` there is scope `local` | `./.mcp.json` | `mcpServers` | JSON |
| antigravity | `~/.gemini/antigravity/mcp_config.json`, `~/.gemini/antigravity-cli/mcp_config.json` | none | `mcpServers` | JSON |
| gemini | `~/.gemini/settings.json` | `./.gemini/settings.json` | `mcpServers` | JSON |
| cursor | `~/.cursor/mcp.json` | `./.cursor/mcp.json` | `mcpServers` | JSON |
| codex | `$CODEX_HOME/config.toml` (default `~/.codex`) | `./.codex/config.toml` | `mcp_servers` | TOML |
| grok | `~/.grok/config.toml` | `./.grok/config.toml` | `mcp_servers` | TOML |
| pi | `~/.pi/agent/mcp.json` | `./.pi/mcp.json` | `mcpServers` | JSON |
| opencode | `$XDG_CONFIG_HOME/opencode/opencode.json` or `.jsonc` (default `~/.config`) | `./opencode.json`, `./opencode.jsonc` | `mcp` | JSONC |

Rules:

- **Transport:** an explicit `type` wins. `stdio` and opencode `local` mean `stdio`. `http`, `streamable-http`, `streamableHttp` and opencode `remote` mean `http`. `sse` means `sse`. With no type, a `command` means `stdio`, and `url`, `httpUrl` or `serverUrl` means `http`. Anything else is `unknown`.
- **Command:** a string, or the first element of a list (opencode). The basename is taken by splitting on `/` and `\`.
- **Enabled:** `disabled: true` (Claude, Cursor, Gemini, pi), `enabled: false` (Codex, Grok, opencode), and Claude's `projects[<root>].disabledMcpjsonServers` for `.mcp.json` servers all give `false`.
- **The project root** is matched against Claude's `projects` keys after `os.path.realpath` on both sides.
- **Bounds:** a file larger than 1 MiB is skipped with error `too_large`. At most 256 servers are read from one file and 1024 in total; past that, error `too_many`. A server whose value is not an object is skipped.
- **Errors:** a missing file is not an error. Bad JSON, JSONC or TOML gives `bad_config`, and an unreadable file gives `unreadable`. Each error is `{harness, source, code}`. Discovery never raises because one harness's file is bad.
- **JSONC** strips `//` and `/* */` comments outside strings and drops trailing commas before `}` or `]`. Then it uses `json.loads`.
- **Order:** sorted by `(harness, scope, name, source)`, so output does not churn.

## Agent harness

`agent.harness` already exists for transcript links (`antigravity` or `claude`). This wave lets any agent carry any harness from the table:

- **CLI:** `event` takes `--harness NAME`. Without it, the CLI uses `TRACKER_HARNESS`; if that is unset and `CLAUDECODE=1`, the harness is `claude`. The harness is stamped on the event the way `host` is.
- **HTTP:** `/api/event` and `/api/set` accept `harness` in the body.
- **Validation:** an unknown harness raises `ValidationError("bad_harness")`. `link --harness` still accepts only `antigravity` and `claude`, because only those two have transcripts the tracker can read.

## Host inventory

- `host register`, local or through client mode, sends `mcp`: the discovered servers on that machine for the project root. `validate_host_record` keeps the record fields above, drops every other key, and drops bad records. It keeps at most 1024.
- **Snapshot:** each `hosts[]` entry carries `mcp`, possibly `[]`.

## Usage from transcripts

- `parse_claude` counts `tool_use` blocks whose `name` is `mcp__<server>__<tool>`. The server is the text between the first and second `__`. Counts are deduplicated by the block's `id`.
- **Sample:** the result has `mcp: {server: calls}`, with at most 64 servers. `clean_sample` validates it: keys are cleaned names, values are non-negative ints. A scrape stores it on the agent with the token counts.
- **Antigravity:** its transcripts do not show MCP calls in a form the tracker can read, so it reports none. Other harnesses have no transcript scraping.

## Snapshot: `agents[].mcp`

```json
{"configured": ["codegraph", "playwright"], "used": {"codegraph": 9}}
```

- **`configured`:** the enabled server names on the agent's host record whose `harness` equals the agent's harness. Sorted, no duplicates.
- **`used`:** taken from the last scrape.

An agent with neither gets no `mcp` key. The model computes this; nothing extra is stored.

## Surfaces

| Surface | What it shows |
|---|---|
| CLI `meta-track mcp [--harness H]` | Discovered servers on this machine: harness, scope, name, transport, command or URL host, `off` if disabled, then errors. `--json` prints `{servers, errors}`. Writes nothing. |
| CLI `show` | One `mcp:` line per agent that has `mcp`: used servers with counts first, then the other configured ones. |
| CLI `hosts --tree` | `mcp:N` on each host that has servers. |
| `GET /api/mcp` | `{servers, errors}` for the server's own machine and root. |
| Dashboard | Agent rows show MCP chips: used servers with counts, configured ones plain. The Hosts panel lists each host's servers grouped by harness. |
| TUI and GUI | The agent detail shows the same `mcp:` line as `show`. |

Every surface prints names through the same text-only path as the rest of the page: no `innerHTML`, and no markup in the TUI.

## Not in scope

- Listing a server's tools, or probing whether it is up.
- MCP usage from harnesses other than Claude.
- Plugin-provided Claude servers and claude.ai connectors are not in any config file. They appear only in `used`.

## Tests

| ID | Input | Expected | Level |
|---|---|---|---|
| TC-MCP01 | A fake home and root with one config per harness, in every shape in the table: stdio, http, sse, opencode local/remote, list command, `disabled`, `enabled=false` | One record per server with the right `harness`, `scope`, `transport`, `command`, `urlHost` and `enabled`; sorted | unit |
| TC-MCP02 | Canaries in `args`, `env`, `environment`, `headers`, URL user info, path and query | No canary appears in `discover` output, `mcp --json`, the host record, the snapshot or `/api/mcp` | security |
| TC-MCP03 | Bad JSON, bad TOML, JSONC with comments, `//` inside strings and trailing commas, a 2 MiB file, an unreadable file, a non-object server, 300 servers in one file | JSONC parses; the rest become `bad_config`, `too_large`, `unreadable`, skipped, or `too_many`; the other harnesses are still read | unit |
| TC-MCP04 | Claude `projects` keyed by a symlinked path to the root, with `mcpServers` and `disabledMcpjsonServers` | `local` records found; the matching `.mcp.json` server has `enabled: false` | unit |
| TC-MCP05 | `event --harness cursor`, `TRACKER_HARNESS=grok`, `CLAUDECODE=1`, `--harness bogus` | The agent's harness is `cursor`, `grok` or `claude`; `bogus` gives `bad_harness` and nothing is written | system |
| TC-MCP06 | A Claude transcript with `mcp__codegraph__explore` twice (same block id repeated across lines), `mcp__plugin_x_y__z` once, and non-MCP tools | `mcp == {"codegraph": 1, "plugin_x_y": 1}` once deduplicated; a scrape stores it | unit |
| TC-MCP07 | A host registered with `mcp`, and agents on it with harness `claude` and `cursor` | `agents[].mcp.configured` holds only that harness's enabled names; `used` comes from the scrape; an agent with neither has no `mcp` key | unit |
| TC-MCP08 | `host register` in client mode | `/api/host` stores `mcp`; unknown keys in a posted record are dropped; more than 1024 records are cut | integration |
| TC-MCP09 | `show`, `hosts --tree`, the TUI and the GUI agent detail on the same snapshot | The same `mcp:` text; the parity test passes | integration |
| TC-MCP10 | A server named `<img src=x onerror=alert(1)>` | Dashboard text shows it literally; no element is created | security |
| TC-MCP11 | 8 harnesses × 256 servers | `discover` finishes in under 200 ms | perf |
