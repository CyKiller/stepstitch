# stepstitch-service

StepStitch backend service: deterministic Playwright compiler, decoupled router factory, and
universal MCP connector. Turns a user-reported bug into a scrubbed event timeline, a
replayability score, and a copyable Playwright reproduction — without capturing screens,
keystrokes, input values, or page text.

## Install the MCP server

Use Python 3.10 or later and a running StepStitch deployment. Install version 0.14.0
with the `mcp` extra in the Python environment your MCP client will use.

```bash
python -m pip install "stepstitch-service[mcp]==0.14.0"
```

Configure your MCP client to launch `python -m stepstitch_service.mcp_cli` over stdio.
For clients that use an `mcpServers` configuration, add this entry and replace the
example URL and token file path.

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
installation environment. Set `STEPSTITCH_BASE_URL` to the full service mount,
including the `/stepstitch/v1` prefix and any host prefix such as `/api`.
Store your StepStitch agent token in a file readable only by your account.
If your client injects secrets through environment variables, it can set
`STEPSTITCH_TOKEN` and omit `STEPSTITCH_TOKEN_FILE`.

After connecting, the client should list 13 read-only or draft-only tools, including
`list_recent_traces`.

See the full project, quickstart, and self-host docs at
[github.com/CyKiller/stepstitch](https://github.com/CyKiller/stepstitch).

<!-- mcp-name: io.github.CyKiller/stepstitch -->
