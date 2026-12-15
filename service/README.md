# stepstitch-service

The engine of [StepStitch](https://github.com/CyKiller/stepstitch), which turns a
user-reported bug into a runnable Playwright test and proves the fix: red before it, green
after it, signed. It records structure (routes, selectors, status codes, error types), not
screens, values typed into fields or page text.

This package holds the server-side scrubber, the replayability score, the deterministic
Playwright compiler, the verified-fix referee, the FixProof signer and verifier, a FastAPI
router factory a host can mount, StepStitch Local, the `stepstitch` command line and the MCP
server. It needs Python 3.10 or later.

## Install

```bash
pip install 'stepstitch-service[local]'   # the CLI and StepStitch Local
pip install 'stepstitch-service[local,mcp]'  # the same, plus the MCP server
```

The base package (`pip install stepstitch-service`) is the library alone: FastAPI, Pydantic
and `cryptography`. No Python setup at all? `npx stepstitch start` runs this package through
uv; see the [`stepstitch` launcher on npm](https://www.npmjs.com/package/stepstitch).

## Run StepStitch Local

```bash
stepstitch start
```

Serves the console and the API on http://127.0.0.1:8321 with a SQLite store in
`.stepstitch/local.db`, bound to loopback only. It generates the admin and ingest tokens and
prints them with the dashboard address. Flags: `--port`, `--db`, `--no-browser`, and
`--connect claude|codex|gemini` to register a coding agent.

## Try the guided demo

```bash
stepstitch start --demo
```

Opens the console on a separate demo store in `.stepstitch/demo/`,
with a small demo bank app on port 8322 that has one planted bug. A guide walks the loop:
the test fails 5 of 5, a fix lands, the test passes 5 of 5 and a hidden check, and you
download a signed `fixproof.json` and check it offline:

```bash
stepstitch proof verify fixproof.json --policy "<demo folder>/proof-policy.json"
```

The demo needs git and Node 20+, and may install the test browser (about 150 MB) once.

## Serve the MCP tools

```bash
stepstitch mcp
```

Serves thirteen read-only or draft operations over stdio, including `get_agent_packet`.
None is destructive, and the server refuses to load if one is. An agent client launches this
command; `stepstitch connect claude` (or `codex`, `gemini`) writes that client's config with
a least-privilege token. See
[Connect a coding agent](https://github.com/CyKiller/stepstitch/blob/main/docs/connect-an-agent.md).

For a client you configure by hand with an `mcpServers` entry, point it at the module and
replace the example URL and token file path:

```json
{
  "mcpServers": {
    "stepstitch": {
      "command": "python",
      "args": ["-m", "stepstitch_service.mcp_cli"],
      "env": {
        "STEPSTITCH_BASE_URL": "https://your-host/api/stepstitch/v1",
        "STEPSTITCH_TOKEN_FILE": "/absolute/path/to/stepstitch-agent-token"
      }
    }
  }
}
```

Use the absolute path to the Python executable if your client does not inherit the
environment the package is installed in. `STEPSTITCH_BASE_URL` is the full service mount,
including the `/stepstitch/v1` prefix and any host prefix such as `/api`. Keep the agent token
in a file only your account can read; a client that injects secrets as environment variables
can set `STEPSTITCH_TOKEN` instead of `STEPSTITCH_TOKEN_FILE`. Once connected, the client
lists the thirteen tools, including `list_recent_traces`.

## Other commands

`stepstitch init` wires an app to a running host, `stepstitch doctor` checks an install,
`stepstitch reproduce <trace id>` runs a reproduction locally, and `stepstitch policy verify`
checks a scrub policy against your own test payloads. `stepstitch <command> --help` lists
every option.

These commands talk to a host at `http://localhost:8000` (a self-hosted server) unless you
pass `--host` or set `STEPSTITCH_HOST`. For StepStitch Local, use
`--host http://127.0.0.1:8321`. `stepstitch connect` on its own also needs
`STEPSTITCH_ADMIN_TOKEN`; `stepstitch start --connect <agent>` does it in one step.

## Links

- [Repository and README](https://github.com/CyKiller/stepstitch)
- [Getting started](https://github.com/CyKiller/stepstitch/blob/main/docs/getting-started.md)
- [Deploy a shared host](https://github.com/CyKiller/stepstitch/blob/main/docs/DEPLOY.md)
- [Operate and secure a host](https://github.com/CyKiller/stepstitch/blob/main/docs/operate.md)
- [API reference](https://github.com/CyKiller/stepstitch/blob/main/docs/api-reference.md)
- [All guides](https://github.com/CyKiller/stepstitch/blob/main/docs/README.md)
- [Security policy](https://github.com/CyKiller/stepstitch/blob/main/SECURITY.md)

Apache-2.0.

<!-- mcp-name: io.github.CyKiller/stepstitch -->
