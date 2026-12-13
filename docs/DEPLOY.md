# StepStitch — deployment & packaging

How to install and run StepStitch as a product. Once a host is running, [operate.md](operate.md)
covers tokens, retention, the audit log and backups. Licensing is in
[../COMMERCIAL.md](../COMMERCIAL.md).

## Run StepStitch Local (one machine, no setup)

StepStitch Local is the packaged host for one machine: a SQLite store, the console and the
API, bound to 127.0.0.1. It needs Node 20+ and [uv](https://docs.astral.sh/uv/); the
launcher runs the pinned `stepstitch-service` through uv, and `--install-uv` lets it install
uv for you.

```bash
npx stepstitch start            # console on http://127.0.0.1:8321, store in .stepstitch/local.db
npx stepstitch start --demo     # 0.15.0 or later: a separate demo store and a demo app on port 8322
```

`start` generates the admin and ingest tokens on first run and prints them, with the
dashboard address, in the terminal. Other flags: `--port` (default 8321), `--db` (another
store path; not allowed with `--demo`), `--no-browser`, and `--connect claude|codex|gemini`
to register a coding agent once the host is up. With Python installed already,
`pip install 'stepstitch-service[local]'` and then `stepstitch start` does the same.

Local is not for a team: it binds to loopback only and keeps one SQLite file. For shared use,
run the ingest host below.

## Try it in one command (no credentials)

Before deploying anything, see the whole product loop offline:

```bash
npm run demo     # generate demo/evidence-bundle.json from the real service modules
npm run smoke    # assert no forbidden field/value survived the scrub
```

This needs the service package importable (`pip install -e ./service` or the repo `.venv`) —
the same precondition as `npm run release-gate:evidence` — and **no** database or
ServiceNow/Salesforce/GitHub/cloud credentials. See [`../demo/README.md`](../demo/README.md)
for the eight-step walk-through and the optional local-Postgres live path.

## The deployable units

StepStitch ships as four things, not one monolith:

| Unit | What it is | Install |
|---|---|---|
| **SDK** (`@stepstitch/tracker`) | browser capture + redaction | `npm i @stepstitch/tracker` |
| **Service** (`stepstitch-service`) | privacy/repro engine — a **library** a host mounts | `pip install stepstitch-service` |
| **MCP connector** | the universal agentic surface | `pip install 'stepstitch-service[mcp]'` |
| **Ingest API host** (`server/`) | a ready-to-run FastAPI app that mounts the service — the Railway/Docker deploy target | `docker build . ` / `railway up` |

The service is a **decoupled router factory**, not a standalone server: the host injects
its own auth + DB and mounts the router. This is deliberate — StepStitch never holds your
identity provider or database. See `contracts/stepstitch.md`. The repo includes a
reference host in `server/` (demo shared-bearer auth + asyncpg) so you can deploy today —
see [Deploy on Railway](#deploy-the-ingest-api-on-railway) below.

## 1. Mount the service in your host app

```python
from stepstitch_service import create_stepstitch_router, generate_playwright_test
from stepstitch_service.profiles import load_profile

router = create_stepstitch_router(
    get_user_id=my_auth_dependency,         # FastAPI dependency
    require_admin=my_admin_dependency,
    execute=db.execute, fetchone=db.fetchone, fetchall=db.fetchall,
    audit=my_audit_sink,
    generate_playwright_test=generate_playwright_test,
    capture_enabled=my_killswitch_flag,     # org-wide incident kill switch
    scrub_policy=load_profile("financial-services-enterprise"),
    # System-of-record draft adapters (optional; host-injected, all Apache-2.0).
    # from stepstitch_service.integrations.bundle import default_draft_adapters
    # draft_adapters=default_draft_adapters(),
)
app.include_router(router, prefix="/api")
```

The **open core runs with no adapters**: every read-only/draft operation works; export
previews return an empty draft set until the system-of-record adapters are injected.

## Deploy the ingest API on Railway

The `server/` host (FastAPI + asyncpg, demo shared-bearer auth) is the deploy target. The
root `Dockerfile` builds it and `railway.json` health-checks `/healthz`.

**Steps**
1. From the repo root: `railway up` (creates the project + service and deploys the Dockerfile).
2. Add a Postgres: `railway add --database postgres` — Railway injects `DATABASE_URL`.
3. Set the variables below, then redeploy.

**Variables to set**

| Variable | Required | Provided by | Notes |
|---|---|---|---|
| `DATABASE_URL` | yes | **Railway Postgres** (auto) | added when you attach the Postgres plugin |
| `PORT` | — | **Railway** (auto) | the Dockerfile binds uvicorn to `$PORT` |
| `STEPSTITCH_ADMIN_TOKEN` | yes (unless SSO) | you | bearer for operator reads/exports, and for registering scoped agents. **Not** what an MCP connector should carry — issue a `repros` agent token instead. Not required when OIDC SSO is enabled (below) |
| `STEPSTITCH_INGEST_TOKEN` | yes | you | bearer the SDK/clients use to POST traces |
| `STEPSTITCH_PROFILE` | no (default FS) | you | `financial-services-enterprise` / `healthcare-strict` / `internal-enterprise` / `open-source-default` |
| `RETENTION_DAYS` | no (default 30) | you | trace-body retention window |
| `STEPSTITCH_ENABLE_ADAPTERS` | no (default on) | you | `0` to run open-core only (no ServiceNow/Salesforce/Genesys drafts) |
| `STEPSTITCH_APP_BASE_URL` | no (recommended) | you | base URL of **your application under test** — where generated reproductions point. Unset, every repro targets `http://localhost:3000` and cannot run in CI. A per-project override lives at `PUT /admin/config/repro`. |

```bash
railway variables \
  --set "STEPSTITCH_ADMIN_TOKEN=$(openssl rand -hex 24)" \
  --set "STEPSTITCH_INGEST_TOKEN=$(openssl rand -hex 24)" \
  --set "STEPSTITCH_PROFILE=financial-services-enterprise"
```

Then point the SDK at `https://<your-app>.up.railway.app/api/stepstitch/v1/session`.

For the MCP connector, **do not hand an agent the admin token.** Register a scoped agent
(`POST /admin/agents` with `{"scope": "repros"}`, or `stepstitch connect <agent>` locally)
and give the connector that token — an agent then reads everything it needs to fix a
failure and cannot record the verdict on its own fix, delete a trace, or change retention.
See [connect-an-agent.md](connect-an-agent.md).

> Demo-grade default: two shared bearer tokens (above). For FI / multi-operator
> deployments, enable **per-operator SSO** below — StepStitch core is unchanged (auth is
> host-injected). Audit events persist to the `stepstitch_audit` table (`make_db_audit`) on a
> separate Reg S-P clock; under SSO each record carries the **real operator identity**, not a
> shared `admin`.

### Operator SSO (OIDC) + RBAC

Set `STEPSTITCH_OIDC_ISSUER` to switch the operator surface from the shared admin token to
**per-operator OIDC** (RS256, validated against the IdP's JWKS). Any standards-compliant OIDC
issuer works. The SDK keeps using `STEPSTITCH_INGEST_TOKEN` (machine auth) — only the human
operator/admin surface uses SSO.

| Variable | Required (SSO) | Notes |
|---|---|---|
| `STEPSTITCH_OIDC_ISSUER` | yes | enables SSO; your IdP's issuer URL, e.g. `https://<your-oidc-issuer>/<tenant>` |
| `STEPSTITCH_OIDC_AUDIENCE` | yes | the API app-registration audience, e.g. `api://stepstitch` |
| `STEPSTITCH_OIDC_JWKS_URI` | no | discovered from the issuer's OpenID config if unset |
| `STEPSTITCH_OIDC_OPERATOR_ROLES` | no (default `stepstitch-operator`) | roles allowed on the read surface |
| `STEPSTITCH_OIDC_ADMIN_ROLES` | no (default `stepstitch-admin`) | roles allowed to deliver / delete / purge (least privilege) |
| `STEPSTITCH_OIDC_ROLES_CLAIM` | no (default `roles`) | JWT claim carrying the issuer's roles |

With SSO on, `STEPSTITCH_ADMIN_TOKEN` is not required. Map the issuer's roles
`stepstitch-operator` (read) and `stepstitch-admin` (destructive) to the relevant operator
groups; an operator without `stepstitch-admin` is denied deliver/delete/purge (403).

### Database migrations

The schema is managed by **Alembic** (`server/migrations/`). The ingest host runs
`alembic upgrade head` automatically at startup (in the FastAPI `lifespan`, before it
serves traffic), so a fresh `DATABASE_URL` is provisioned on first deploy with no manual
step. Migrations run on a sync psycopg2 engine and are independent of the asyncpg runtime
pool.

To apply migrations manually (e.g. against a new environment):

```bash
cd server
DATABASE_URL=postgresql://user:pass@host:5432/db alembic upgrade head
```

To author a new revision:

```bash
cd server
DATABASE_URL=... alembic revision -m "describe the change"   # creates versions/<rev>.py
# edit the generated upgrade()/downgrade(), then:
DATABASE_URL=... alembic upgrade head
```

The baseline revision `0001` applies `server.db.SCHEMA_SQL` verbatim, so the migrated
schema is identical to the idempotent `ensure_schema` used by the test harness.

**Adopting Alembic on an existing (pre-Alembic) database.** A database created by an
earlier release already has the three tables but no `alembic_version` row. The baseline is
written with `CREATE TABLE IF NOT EXISTS`, so the first boot on this release stamps the DB
to `0001` cleanly with no data loss. To keep the version table honest, **ship this
baseline-bearing release on its own and let every environment boot on it once (so each DB
is stamped to `0001`) before introducing any `0002`.** For a live DB you can pre-stamp
without running DDL: `cd server && DATABASE_URL=... alembic stamp head`.

**Multiple instances starting at once.** The baseline is fully idempotent, so concurrent
startups are safe. A *future non-idempotent* migration (e.g. an `ALTER TABLE` or a
backfill) is not — two instances racing `upgrade head` could both attempt it. For such
migrations, run them as a one-shot job / init step (not in every instance's `lifespan`),
or guard `command.upgrade` with a Postgres advisory lock.

### Ingest limits — what a report may cost

The ingest token is in every customer's page, so anyone can read it and send reports. The
host bounds what that costs, on by default (`service/stepstitch_service/ingest_limits.py`):

| Setting | Default | Over the limit |
|---|---|---|
| `STEPSTITCH_INGEST_MAX_BYTES` | 262144 (256 KiB) | 413, before the body is parsed |
| `STEPSTITCH_INGEST_RATE_PER_MINUTE` | 60 per client address | 429 with `Retry-After` |
| `STEPSTITCH_INGEST_GLOBAL_RATE_PER_MINUTE` | 600 from everyone | 429 with `Retry-After` |

`0` disables a limit; anything that is not a whole number stops the host at startup rather
than running unlimited. The report schema also caps fields: 500 footsteps (the SDK sends
50 by default), 2048-character routes, 1024-character selectors and labels, a
10,000-character note, and 64 metadata keys — over any of them is a 422.

**Behind a proxy** (Railway, a load balancer, an ingress), the host sees the proxy's address
unless uvicorn is told to trust it: set `FORWARDED_ALLOW_IPS` to the proxy's address (or
`*` only when nothing else can reach the container). Without it every client shares one
per-client budget — coarser, never unlimited — and the global ceiling still holds.
`X-Forwarded-For` is never read directly, because a sender can set it to anything.

Limits are per process: with several replicas, each enforces its own. A refused report is
logged as a once-a-minute summary rather than per request, so a flood of refusals cannot
become a flood of log lines.

## 2. Deployment posture — the `STEPSTITCH_PROFILE` knob

A profile is a named scrub posture; it may only *tighten* the privacy boundary, never
weaken it. Pick per vertical (drift-guarded by `test_profiles.py`):

| Profile | free-text | forbidden keys |
|---|---|---|
| `financial-services-enterprise` (default) | scrub | drop |
| `healthcare-strict` | disabled | reject (422) |
| `internal-enterprise` | scrub (longer notes) | drop |
| `open-source-default` | scrub | drop |

## 3. Run the MCP connector (the universal agentic surface)

```bash
pip install 'stepstitch-service[mcp]'
export STEPSTITCH_BASE_URL="https://stepstitch.internal/api/stepstitch/v1"
export STEPSTITCH_TOKEN="<operator-bearer-token>"   # admin; reads are audited
stepstitch mcp
```

This is the **operator** path, and the token is an admin credential. A coding agent must
never be given one — it could then record a verdict on its own fix. Connect those with
`stepstitch connect <agent>`, which issues a scoped token instead
([connect-an-agent.md](connect-an-agent.md)).

Or containerized (`service/Dockerfile.mcp`):

```bash
docker build -f service/Dockerfile.mcp -t stepstitch-mcp ./service
docker run --rm -i \
  -e STEPSTITCH_BASE_URL="https://stepstitch.internal/api/stepstitch/v1" \
  -e STEPSTITCH_TOKEN="$OPERATOR_TOKEN" stepstitch-mcp
```

Register it with any MCP client — see [../copilot/MCP-SETUP.md](../copilot/MCP-SETUP.md).
Transport is stdio today; remote clients (Copilot Studio) front it with streamable-HTTP.

## 4. Open-core boundary (a layering rule, not licensing)

Everything in this repo is Apache-2.0 today (see [../COMMERCIAL.md](../COMMERCIAL.md)). An
import boundary is still **enforced** — but as a *layering* rule, not a license one:
`test_open_core_boundary.py` (dependency-free AST check) and the import-linter contract in
`service/pyproject.toml` (`[tool.importlinter]`, run by `lint-imports`) both prove no core
module imports a *concrete* adapter. The adapters live in this repo and are import-isolated,
so the adapter set stays swappable without touching core.

## Published packages

Each release publishes the same version everywhere, from one tag, after a human approves the
run. The process is in [RELEASING.md](RELEASING.md); the supply-chain artifacts (SBOM, SRI
hash, provenance) are in [../RELEASE.md](../RELEASE.md).

| Package | Registry | What it is |
|---|---|---|
| `@stepstitch/tracker` | npm | the browser SDK |
| `stepstitch` | npm | the launcher behind `npx stepstitch` |
| `stepstitch-service` | PyPI | the engine, the CLI and the MCP server |
| `stepstitch-api`, `stepstitch-mcp` | GHCR | container images of the ingest host and the MCP connector |
