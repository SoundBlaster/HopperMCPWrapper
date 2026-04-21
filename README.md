# HopperMCPWrapper

Expose Hopper Disassembler's MCP server to Codex over `streamable HTTP`.

The package and CLI currently use the name `hopper-codex-mcp-http-bridge`.

This project exists because Hopper's bundled `HopperMCPServer` does not behave like a normal framed stdio MCP server in every client setup. Instead of wiring Codex directly to Hopper over stdio, this bridge does:

`Codex -> streamable HTTP -> this bridge -> HopperMCPServer`

That avoids the stdio edge cases and gives Codex a transport it handles cleanly.

## What it does

- Starts a local HTTP MCP server on `http://127.0.0.1:8765/mcp/`
- Talks to Hopper over its native newline-delimited JSON protocol
- Mirrors Hopper's `tools/list` and `tools/call`
- Installs a `launchd` agent so the bridge starts automatically on macOS login
- Rewrites `~/.codex/config.toml` to point `HopperMCPServer` at the local HTTP endpoint

## Requirements

- macOS
- Hopper 6.x installed at:
  - `/Applications/Hopper Disassembler.app/Contents/MacOS/HopperMCPServer`
- Codex CLI / desktop with MCP support
- Python 3.10+

## Quick Start

```bash
git clone https://github.com/YOUR_NAME/HopperMCPWrapper.git
cd HopperMCPWrapper
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e .
hopper-codex-mcp-http-bridge install
```

Then fully restart Codex.

## What `install` changes

`hopper-codex-mcp-http-bridge install` will:

1. Write or update this block in `~/.codex/config.toml`:

```toml
[mcp_servers.HopperMCPServer]
url = "http://127.0.0.1:8765/mcp/"
tool_timeout_sec = 300
```

2. Create a `launchd` agent at:

```text
~/Library/LaunchAgents/io.github.egor.hopper-codex-mcp-http-bridge.plist
```

3. Load that agent with `launchctl`

## Verify

Bridge health:

```bash
curl http://127.0.0.1:8765/healthz
```

Package status:

```bash
hopper-codex-mcp-http-bridge status
```

Codex MCP config:

```bash
codex mcp list --json
```

Expected result: `HopperMCPServer` should appear as a `streamable_http` server with URL `http://127.0.0.1:8765/mcp/`.

## Commands

Run the bridge manually:

```bash
hopper-codex-mcp-http-bridge serve
```

Install:

```bash
hopper-codex-mcp-http-bridge install
```

Uninstall:

```bash
hopper-codex-mcp-http-bridge uninstall
```

Show status:

```bash
hopper-codex-mcp-http-bridge status
```

## Useful Options

Custom port:

```bash
hopper-codex-mcp-http-bridge install --port 9876
```

Only write files, do not call `launchctl`:

```bash
hopper-codex-mcp-http-bridge install --no-load-agent
```

Remove launch agent but keep the Codex config block:

```bash
hopper-codex-mcp-http-bridge uninstall --keep-config
```

## Logs

Main bridge log:

```text
~/.codex/log/hopper-mcp-http-bridge.log
```

`launchd` stdout/stderr:

```text
~/.codex/log/hopper-mcp-http-bridge.log.stdout.log
~/.codex/log/hopper-mcp-http-bridge.log.stderr.log
```

## Notes

- `Auth: Unsupported` for this MCP server in Codex is normal.
- This bridge is intentionally tiny: it forwards Hopper tools and keeps prompts/resources empty.
- If you already have a `HopperMCPServer` block in `~/.codex/config.toml`, `install` replaces just that block and leaves the rest of the file alone.

## Development

Editable install:

```bash
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e .
```

Run directly from source:

```bash
python -m hopper_codex_mcp_bridge serve
```
