# StepStitch licensing

**Everything in this repository is Apache-2.0** ([LICENSE](LICENSE)): the SDK, the
privacy/repro engine, the MCP connector, the host, and every concrete adapter. There is no
closed component and no separately licensed edition.

## What is in the repository

- **SDK** — `src/` (`@stepstitch/tracker`): privacy-by-default capture + redaction.
- **Service core** — `service/stepstitch_service/`: `scrubber`, `compiler`, `replayability`,
  `router`, `retention`, `profiles`, `compliance`, and the adapter **framework**
  `integrations/base.py`.
- **Universal MCP connector** — `mcp_server.py`, `mcp_cli.py`.
- **System-of-record adapters** — `integrations/bundle.py` + the concrete `servicenow.py`,
  `salesforce.py`, `genesys.py`, `github.py`, `linear.py` and `slack.py` draft builders.
- **Optional governed direct-write** — `service/stepstitch_service/delivery/`: off by
  default, human-approval-gated.

## The boundary that remains (architecture, not licensing)

An import boundary is enforced as a **layering rule**, not a licensing one: the core never
imports a *concrete* adapter, and adapters only ever see the sanitized `TraceSummary`. This
keeps the scrub boundary intact and the adapter set swappable. It is proven by
[`service/tests/test_open_core_boundary.py`](service/tests/test_open_core_boundary.py)
and the `[tool.importlinter]` contract in [`service/pyproject.toml`](service/pyproject.toml).
