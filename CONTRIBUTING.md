# Contributing to StepStitch

Thanks for your interest in StepStitch — privacy-safe issue→repro infrastructure. The
project is Apache-2.0 and welcomes contributions: bug fixes, new connectors, docs, and
tests.

## Finding something to work on

- Issues labelled `good first issue` are small and self-contained; `help wanted` marks
  larger ones the maintainer would welcome help with.
- For anything larger than a bug fix — a new connector, a change to the scrubber or the
  agent surface, a new public API — start a thread in
  [GitHub Discussions](https://github.com/CyKiller/stepstitch/discussions) first, so the
  approach is agreed before you write the code.

## Repository layout

| Path | What it is |
|---|---|
| `src/` | The browser SDK, `@stepstitch/tracker` (TypeScript, zero runtime dependencies) |
| `service/` | The engine (`stepstitch_service`): scrubber, compiler, runner, CLI and MCP server |
| `server/` | The ingest host: a FastAPI app over Postgres that mounts the service |
| `packages/cli-shim/` | The `stepstitch` npm package behind `npx stepstitch` |
| `web/` | The project website (Next.js) |
| `examples/` | Runnable integrations and fixtures |
| `tests/`, `scripts/`, `docs/` | SDK tests, proof and build scripts, documentation |

## The one rule that governs everything: never leak NPI

StepStitch's entire value is that it **cannot** leak non-public personal information. Any
change must preserve this:

- Drafts and writes are built **only** from the sanitized `TraceSummary`
  (`service/stepstitch_service/integrations/base.py`) — never raw footsteps, the free-text
  explanation, the user id, page text, request/response bodies, headers, cookies, or full
  URLs.
- The server-side scrubber (`scrubber.py`) is the trust boundary; the backend never trusts
  the client.
- The MCP / Copilot agent surface stays **read-only / draft-only**
  (`assert_no_destructive_operation()` in `mcp_server.py`). Destructive or direct-write
  capabilities are never exposed as autonomous agent tools.

If your change touches capture, scrubbing, drafts, or the agent surface, expect extra
scrutiny and add a proof test.

## Development setup

### Prerequisites

- **Node 22.12 or later** for development: the test runner (vitest 5) needs it. The
  published SDK itself supports older Node (`engines` in `package.json`: `>=18.18.0`).
- **Python 3.10 or later** for `service/` and `server/`.
- **Postgres** only for the ingest host in `server/` and its real-database tests.
- For the end-to-end proofs (`npm run test:e2e-proof` and friends): the service with its
  local-mode server, `pip install "./service[local]"`, and Chromium,
  `npx playwright install chromium`.

```bash
# SDK (TypeScript)
npm install
npm run type-check
npm test                # includes the redaction-proof gate
npm run test:e2e-proof  # compiles a trace and runs the Playwright repro in Chromium

# Service (Python)
python -m venv .venv && source .venv/bin/activate
pip install -e "service[test,mcp,lint]"
pytest service/tests -q

# Ingest host (FastAPI). Copy the env template, point it at a Postgres, then:
cp server/.env.example server/.env   # fill in DATABASE_URL + tokens
pip install -r server/requirements.txt
uvicorn server.app:app --reload --env-file server/.env
```

`server/app.py` reads its configuration only from the process environment, so the
`--env-file` flag is what loads `server/.env`. Migrations apply automatically on startup.
To run them by hand, `DATABASE_URL` must be in the environment as well, because
`server/migrations/env.py` reads it from there and not from `alembic.ini`:

```bash
set -a && . server/.env && set +a
(cd server && alembic upgrade head)
```

### Checks before you push

This repository ships no git hooks — hooks are per-clone local tooling, and one that
arrives with a checkout runs someone else's code on your machine on every push. Nothing
here configures `core.hooksPath`, and `npm install` does not touch your git configuration.

If you want the same checks locally that CI runs on your PR
(`.github/workflows/ci.yml`), run them directly:

```bash
# SDK (root)
npm run type-check && npm test

# Service
pytest service/tests -q
(cd service && lint-imports)                  # the import-linter layering contract
ruff check service/stepstitch_service
(cd service && mypy stepstitch_service)

# Ingest host (needs server/requirements.txt, plus ruff and mypy)
ruff check server && mypy server
pytest server/tests -q   # the real-Postgres round-trip runs only when
                         # STEPSTITCH_TEST_DATABASE_URL points at a Postgres; else it skips

# Website
cd web && npm ci && npm run lint && npx tsc --noEmit && npm test && npm run build
```

Wire those into your own global hooks if you like — that is your configuration to make.

**Test counts are part of the docs.** The Gates table in `docs/STATUS.md` records how many
tests each suite collects, and each suite checks its own row. Adding or removing a test
changes that count, and CI fails until the row is updated in the same PR.

Commit under whatever name and email you normally use. This repository does not check
authorship or commit trailers.

## Definition of Done

Every capability must be backed by **code AND a named, green test**. PRs without a test for
new behavior will be asked to add one. Keep `docs/STATUS.md` and `README.md` claims truthful
— if you change a count or a guarantee, update the docs in the same PR.

## Adding a connector / adapter

The adapter framework (`integrations/base.py`) is the only public extension seam:

1. Subclass `DraftAdapter` and build a **flat** draft via `assert_flat` (scalars only, no
   forbidden keys).
2. Derive every field from `TraceSummary` — nothing else.
3. Add tests proving flatness and that no forbidden key or planted marker survives (the
   [conformance kit](docs/connectors.md#2-prove-it-with-the-conformance-kit) does this for you).
4. Adapters may import **only** `integrations.base` — never core internals. This layering is
   enforced by `service/tests/test_open_core_boundary.py` and the import-linter contract in
   `service/pyproject.toml` (`[tool.importlinter]`).

## Pull request checklist

- [ ] Tests added/updated and green (`npm test`, `npm run test:e2e-proof`, `pytest service/tests -q`)
- [ ] Test counts in the `docs/STATUS.md` Gates table updated if you added or removed tests
- [ ] `npm run type-check` clean
- [ ] No new runtime dependency in the SDK (zero-dep invariant; SBOM gate enforces this)
- [ ] Privacy invariant preserved; `tests/redaction-proof.test.ts` + `test_compliance.py` green
- [ ] Docs updated if behavior or claims changed
- [ ] Conventional Commit title (e.g. `feat:`, `fix:`, `docs:`) so release-please can version

## Reporting security issues

Do **not** open a public issue for vulnerabilities. See [SECURITY.md](SECURITY.md).

## License

Contributions are accepted under the project's [Apache-2.0 License](LICENSE), the same
license the project is distributed under (inbound = outbound). No CLA and no DCO
sign-off is required.
