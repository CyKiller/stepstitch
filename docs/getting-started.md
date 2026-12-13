# Getting started

The fastest path from `npm install` to a compiled Playwright reproduction. Everything
here is self-hosted and Apache-2.0 — no account, no SaaS, no credentials.

## Start here: the guided demo

```bash
npx stepstitch start --demo
```

This needs StepStitch 0.15.0 or later, Node 20+, git and uv. `npx stepstitch` runs the engine through uv; if uv is not
installed, the launcher stops and prints the one command that installs it, or add
`--install-uv` and it installs uv for you (it downloads uv from astral.sh).

It opens the console on a separate demo store in `.stepstitch/demo/`, so your real local
store is untouched. Everything the demo writes stays in that folder, and a `.gitignore`
there keeps it out of your commits. It serves a small demo bank app with one planted bug on
its own loopback port (8322 by default, the next free port if that is taken). A guide in the console walks the loop: run the
test 5 times (it fails 5 of 5), apply the fix (a real git commit in the demo repository),
verify it (5 of 5 pass, and the hidden check passes), then download the signed proof and
check it offline. Run this in the folder where `fixproof.json` was saved. The guide shows
the command with the full path of the demo folder filled in:

```bash
npx stepstitch proof verify fixproof.json --policy "<demo folder>/proof-policy.json"
```

The first run may ask to install the test browser, about 150 MB, once. There are no
fallbacks: without git it stops with a plain message.

Prefer to watch first? The [red-to-green demo](https://stepstitch.vercel.app/demo) runs
the whole loop end-to-end in the browser.

## The guided path

With a local host running (`npx stepstitch start`), one command scaffolds the wiring
below into your app — the same-origin ingest proxy, a safe tracker wrapper, and the
report control — detects your framework, configures a synthetic reproduction, and sends
one sample report so you can see a trace in the console immediately:

```bash
npx stepstitch init --host http://127.0.0.1:8321
```

Export `STEPSTITCH_INGEST_TOKEN` and `STEPSTITCH_ADMIN_TOKEN` first, with the values
`npx stepstitch start` printed (the admin token is the part of the dashboard address after
`#ss=`). Without them, `init` still writes the files but skips the sample report and the
reproduction settings. For a plain browser app, the generated proxy listens on port 8322,
the same default as the demo app, so stop the demo first.

The console's **Setup** page shows the same path as four live steps and marks each one done
once the host can see it is true (the agent step is done when a connected agent has read
evidence): capture with `npx stepstitch init` and an ingest token on Local, test
against your app, verify fixes in CI (it offers a downloadable `stepstitch-repro.yml` and a
CI token that can only report results), and connect your coding agent.

It never overwrites a file you have edited, never writes a credential into a file, and
`npx stepstitch init --uninstall` removes exactly what it created. The manual steps
below remain the reference for what the generated files do.

## 1. Install the SDK

```bash
npm install @stepstitch/tracker
```

The browser SDK has **zero runtime dependencies**. Capture is OFF until you call
`grantConsent()`, and it honors GPC / Do-Not-Track.

## 2. Wire it into your app

<!-- doc-example:wire-up-ts -->
```ts
import { StepStitchTracker } from "@stepstitch/tracker"

const tracker = new StepStitchTracker({
  appId: "your-app",
  ingestEndpoint: "/api/stepstitch/v1/session", // same-tenant only
})

// after your consent manager confirms opt-in:
tracker.grantConsent("v1")

// from your own API client (the SDK does NOT patch fetch):
if (!res.ok) tracker.recordApiError(res.status, res.url, "POST")

// from a "Report a bug" control:
const { traceId } = await tracker.submitTrace("Pay button did nothing", projectId)
```

The SDK never captures input values, page text, screens, or raw URLs — only the
structural footsteps needed to reproduce the bug. See `tests/redaction-proof.test.ts` for
the guarantees.

## 3. Run the ingest host

The browser posts to your own server route, which forwards to a StepStitch host. The
backend **never trusts the client**: every report is scrubbed again on the server before it
is stored. On one machine, StepStitch Local is the whole host: `npx stepstitch start` serves
it on port 8321 and prints both tokens.

For a shared host, run the reference host in `server/` against your own Postgres. It reads
four variables and refuses to start without the database URL and the two tokens (the
admin token is not needed under OIDC sign-in). From a
checkout of this repository (macOS and Linux; on Windows use `docker compose up --build -d`):

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install ./service
pip install -r server/requirements.txt
export DATABASE_URL=postgres://localhost/stepstitch
export STEPSTITCH_INGEST_TOKEN=dev-ingest      # your server route sends reports with this
export STEPSTITCH_ADMIN_TOKEN=dev-admin        # the operator reads evidence with this
export STEPSTITCH_APP_BASE_URL=https://staging.your-app.example   # where tests point
uvicorn server.app:app --port 8000             # serves /api/stepstitch/v1/* and /dashboard
```

What each token may do is in [Operate and secure a host](operate.md#tokens). OIDC sign-in,
roles and deployment profiles are in [DEPLOY.md](DEPLOY.md).

## 4. Get the replayability score and the compiled repro

Once a report is stored, an operator (or an agent over MCP) can read its score and pull a
deterministic Playwright test. Replace `<trace_id>` with the id the ingest call returned:

```bash
# is this bug reproducible? A 0-1 score, an A-F grade and the reasons
curl -H "Authorization: Bearer $STEPSTITCH_ADMIN_TOKEN" \
  http://localhost:8000/api/stepstitch/v1/session/<trace_id>/replayability

# the compiled reproduction, as JSON (text only; StepStitch never runs it against production)
curl -H "Authorization: Bearer $STEPSTITCH_ADMIN_TOKEN" \
  http://localhost:8000/api/stepstitch/v1/session/<trace_id>/playwright
```

On StepStitch Local, use `http://127.0.0.1:8321` and the admin token from the dashboard
address (the part after `#ss=`).

The compiled test runs **red** while the bug is present and turns **green** once the fix
lands — that pre-fail to post-pass transition is what gets recorded as `confirmed_fixed`
in the regression corpus, provided CI ran the hash-pinned spec and the fix changed no tests
(the generated workflow does both — see [verified-fix.md](integrations/verified-fix.md)).

## 5. Try it with no backend at all

The credential-free demo runs the full pipeline (scrub → score → compile → draft → verify)
against the real service modules, with no database or network. It imports those modules,
so Python 3.10+ and the service package are prerequisites:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install ./service
npm run demo   # writes demo/evidence-bundle.json — deterministic, re-runs identical
```

## The console front pages

The console opens on one of four front pages. Use "View as" in the sidebar to switch. The choice is kept in your browser, and every page and every piece of data stays reachable from every role.

- **Engineering** is the failure queue: what needs a person, and the newest link on each failure.
- **Support** finds the status of one customer's report. It shows no test code and nothing the customer typed.
- **Security** shows what the host holds and who can reach it: retention, tokens, the audit log.
- **Leadership** shows whether customer bugs are getting fixed, and how many fixes are proven.

To run the console from your own page instead, see [Build your own console](build-your-own-console.md). To run and lock down a host, see [Operate and secure a host](operate.md). The [docs index](README.md) lists every guide.

## Where to go next

- **Self-host quickstart (hosted page)** — [stepstitch.vercel.app/quickstart](https://stepstitch.vercel.app/quickstart)
- **Deploy & configuration** — [`docs/DEPLOY.md`](DEPLOY.md)
- **Build a connector** — [`docs/connectors.md`](connectors.md) (the `DraftAdapter` SDK + conformance kit)
- **Agent networks & MCP** — [`docs/AGENTS.md`](AGENTS.md)
- **Frozen wire contract** — [`contracts/stepstitch.md`](../contracts/stepstitch.md)
- **Compliance evidence** — [`COMPLIANCE-EVIDENCE.md`](../COMPLIANCE-EVIDENCE.md)
