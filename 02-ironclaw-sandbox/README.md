# 02 · IronClaw sandbox

How to give an [IronClaw](https://docs.ironclaw.com/) agent a tool that runs
in a locked-down WebAssembly sandbox, plus a runtime config that defaults to
local Ollama.

| File | What it is | Where it goes |
|---|---|---|
| [`config.template.toml`](config.template.toml) | Runtime config: profile, LLM, budget caps | `~/.ironclaw/reborn/config.toml` |
| [`room_lookup/`](room_lookup/) | One sandboxed WASM tool as an extension package | Imported through the IronClaw web UI |

## Why a sandbox?

The LLM chooses what arguments your tool gets. Prompt injection, a malicious
web page, or a plain model mistake can make a tool do things you never
intended. IronClaw runs each WASM tool in a [wasmtime](https://wasmtime.dev/)
sandbox. **By default the tool gets nothing**: no files, no network, no
secrets, and only a fixed CPU and memory budget. Every capability is an
explicit opt-in in the tool's `manifest.toml`.

Mental model: **deny by default, allow the minimum, cap everything.**

| Protection | How IronClaw does it | Where you set it |
|---|---|---|
| Network allowlist | Every request goes through the host's egress proxy. Hosts that aren't listed are refused before a connection opens. | `network_targets` in `manifest.toml` |
| Exfiltration cap | Outbound bytes are capped per tool. | `max_egress_bytes` in `manifest.toml` |
| No secrets in the tool | Credentials are injected by the proxy into requests for the named host only. The WASM code never holds the raw secret, and tools can't read host env vars. | `[[tools.credentials]]` in `manifest.toml` |
| Approval gate | The user approves the first model-initiated call. | `origin_gate_matrix`, `default_permission` |
| CPU cap ("fuel") | Each WASM instruction burns fuel; at zero the tool is killed. Unlike a timeout, it's deterministic, so infinite loops fail fast and reproducibly. | Global: `WASM_FUEL_LIMIT` env var (default 100,000,000) |
| Memory cap | Allocations past the limit trap and kill the tool. | Global: `WASM_MEMORY_LIMIT` env var, in bytes (default 16 MB) |
| Spend cap | Agent runs pause once the USD budget is hit. | `[budget]` in `config.template.toml` |

Fuel and memory limits apply to all WASM tools, not to one tool. The
defaults are already tight, so leave them alone unless a tool actually traps.

## Set up

```bash
# 1. Install IronClaw (docs.ironclaw.com/quickstart), then:
ironclaw config path
cp config.template.toml ~/.ironclaw/reborn/config.toml
ironclaw doctor
```

```bash
# 2. Run it and open the web UI
ironclaw serve
```

3. Build `room_lookup/wasm/room_lookup.wasm` (a Rust WASM component; see the
   [tool extension guide](https://docs.ironclaw.com/extensions/building-a-tool)).
   It isn't included here.
4. Package the `room_lookup/` folder, import it from **Extensions** in the web
   UI, then `ironclaw extension install room_lookup`.

## Gotchas

- **MCP servers must speak HTTP(S).** IronClaw rejects stdio MCP servers, so
  `../01-mcp-starter` can't be attached as it stands. MCP servers are also
  packaged as extensions (an `[mcp]` section in a manifest), not listed in
  config.
- **No `require_attestation` setting exists.** Verify the NEAR AI TEE quote
  yourself with [`../03-attestation`](../03-attestation/).
- **No max-iterations setting exists.** Use the `[budget]` caps instead.
- **Unknown manifest fields are rejected.** Stick to fields from the docs or
  the shipped manifests in
  [nearai/ironclaw](https://github.com/nearai/ironclaw/tree/main/crates/extensions/packages).
- **Campus & Industrial Operations connectors:** add one package per connector, each with its own tight
  `network_targets`. Any tool that writes (books, sends, deletes) needs
  `"external_write"` in `effects` and `default_permission = "ask"`.
