# StepStitch

[![npm](https://img.shields.io/npm/v/@stepstitch/tracker?color=cb3837&logo=npm)](https://www.npmjs.com/package/@stepstitch/tracker)
[![CI](https://github.com/CyKiller/stepstitch/actions/workflows/ci.yml/badge.svg)](https://github.com/CyKiller/stepstitch/actions/workflows/ci.yml)
[![CodeQL](https://github.com/CyKiller/stepstitch/actions/workflows/codeql.yml/badge.svg)](https://github.com/CyKiller/stepstitch/actions/workflows/codeql.yml)
[![Release](https://img.shields.io/github/v/release/CyKiller/stepstitch?sort=semver&color=10b981)](https://github.com/CyKiller/stepstitch/releases)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](https://github.com/CyKiller/stepstitch/blob/main/LICENSE)
[![Website](https://img.shields.io/badge/website-stepstitch.vercel.app-10b981)](https://stepstitch.vercel.app)

StepStitch turns a user-reported bug into a runnable Playwright test, then proves the fix:
the test fails before the fix, passes after it, and the result is signed.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/red-to-green-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/red-to-green-light.svg">
  <img src="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/red-to-green-light.svg" alt="The StepStitch loop: a user reports a bug, StepStitch compiles a Playwright test from the report, the test fails 5 of 5 runs (red), a fix lands, the same test passes 5 of 5 runs and a hidden check (green), and a signed fix proof is written.">
</picture>

It records structure, not content: routes, element selectors, status codes and error types.
It does not record screens, values typed into fields, page text or raw URLs. The browser SDK
has zero runtime dependencies, and everything here is Apache-2.0 and self-hosted.

StepStitch ships as three packages: the browser SDK
[`@stepstitch/tracker`](https://www.npmjs.com/package/@stepstitch/tracker) on npm (this page
is also its npm page), the one-command launcher [`stepstitch`](https://www.npmjs.com/package/stepstitch)
on npm, and the engine, command line and MCP server
[`stepstitch-service`](https://pypi.org/project/stepstitch-service/) on PyPI.

## Quickstart

There are three ways in. Start with the demo; it needs nothing from your own app.

### Watch it fix a bug, start to finish (Node 20+, Git and uv)

```bash
npx stepstitch start --demo
```

`npx stepstitch` runs the engine through [uv](https://docs.astral.sh/uv/). If uv is not installed, the launcher stops and
prints the command that installs it. Add `--install-uv` to let the launcher install uv for
you (it downloads uv from astral.sh).

What you'll see in the terminal (the tokens are generated for your machine):

```text
StepStitch Local
  Dashboard:     http://127.0.0.1:8321/dashboard#ss=<admin token>
  Ingest token:  <ingest token>
  Local store:   .stepstitch/demo/demo.db
  Demo app:      http://127.0.0.1:8322
  Bound to 127.0.0.1 only. Ctrl+C stops it; the store persists.
```

The console opens in your browser (add `--no-browser` to skip that). The demo uses its own
store in `.stepstitch/demo/`, so a real local store is untouched, and a `.gitignore` there
keeps it out of your commits. The demo app is a small bank with one planted bug, kept in
its own git repository and served on port 8322 (the next free port if 8322 is taken). A
guide in the console walks the loop:

1. Run the test 5 times. It fails 5 of 5.
2. Apply the fix. It is a real git commit in the demo repository.
3. Verify the fix. The test passes 5 of 5 and the hidden check passes too.
4. Download the signed proof (it saves as `fixproof.json`) and check it offline, with no
   network. Run this in the folder where `fixproof.json` was saved. The guide shows the
   command with the full path of the demo folder filled in:

   ```bash
   npx stepstitch proof verify fixproof.json --policy "<demo folder>/proof-policy.json"
   ```

The first run may ask to install the test browser, about 150 MB, once. Without git the demo
stops with a plain message. Prefer to watch first? The
[red-to-green demo page](https://stepstitch.vercel.app/demo) shows the same loop.

<img src="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/demo-terminal.svg" alt="A terminal running the guided demo: StepStitch Local starts; in the console the test fails 5 of 5, the fix is committed, the test passes 5 of 5 and the hidden check passes; then stepstitch proof verify prints eight PASS lines and proof verified (8/8 checks passed)." width="100%">

### The console

One console, with a front page for each person who touches a bug. Engineering sees what
needs them, grouped by the next action:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/console-engineering-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/console-engineering-light.png">
  <img src="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/console-engineering-light.png" alt="The Engineering front page of the StepStitch console: failures grouped by what to do next, with the newest fix attempt beside each one." width="100%">
</picture>

<details>
<summary>Support, Security and Leadership, and one failure from report to proof</summary>

**Support: "Where is this customer's report?"** A status to repeat to the customer, with no
tests, no code and nothing the customer typed.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/console-support-dark.png">
  <img src="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/console-support-light.png" alt="The Support page: a report looked up by its reference shows Fixed and proven, and the sentence to tell the customer." width="100%">
</picture>

**Security: "What StepStitch holds, and who can reach it."** Retention, the privacy profile,
each token with what it can do and when it was last used, and the audit log. There is no
delete button.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/console-security-dark.png">
  <img src="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/console-security-light.png" alt="The Security page: retention, privacy profile, tokens with their scope and last use, and the audit log." width="100%">
</picture>

**Leadership: "Are customer bugs getting fixed, and can we prove it?"** Only proven fixes
count.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/console-leadership-dark.png">
  <img src="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/console-leadership-light.png" alt="The Leadership page: median time from report to proven fix, fixes proven per week, and counts by app." width="100%">
</picture>

**One failure.** The lifecycle strip in plain words, and the measured red then green.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/console-failure-dark.png">
  <img src="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/console-failure-light.png" alt="A failure page: reported, test written, failed 5 of 5, then passed 5 of 5 after the fix." width="100%">
</picture>

</details>

The screenshots are the hosted sample, a working copy of the console over made-up data.
Open it from [stepstitch.vercel.app/dashboard](https://stepstitch.vercel.app/dashboard) and
click through without installing anything.

### Connect your app

**1. Run StepStitch Local.** It stores everything in a SQLite file, binds to 127.0.0.1 and
serves the console on port 8321:

```bash
npx stepstitch start
```

**2. Scaffold the wiring in your app's folder.** `init` detects Next.js, Express or a plain
browser app, writes a `stepstitch/` folder with a same-origin ingest proxy and a tracker
wrapper, and sends one sample report. First export the two tokens that `start` printed, as
`STEPSTITCH_INGEST_TOKEN` and `STEPSTITCH_ADMIN_TOKEN` (the admin token is the part of the
dashboard address after `#ss=`). Without them, `init` skips the sample report and the
reproduction settings. The console's Setup page shows the command with your values filled
in:

```bash
npx stepstitch init --host http://127.0.0.1:8321
```

`init` never overwrites a file you edited and never writes a token into a file.
`npx stepstitch init --uninstall` removes exactly what it wrote. For a plain browser app the
generated proxy listens on port 8322, the same default as the demo app, so stop the demo
before you run both.

**Or wire the SDK by hand.**

```bash
npm install @stepstitch/tracker
```

Capture is off until your app calls `grantConsent()`, and the SDK honors Global Privacy
Control and Do Not Track:

<!-- doc-example:usage-ts -->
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

// from your own frontend error boundary (no raw messages or stacks):
tracker.recordFrontendException("ChunkLoadError", "/static/app-abc123.js", 41, 2)

// from a "Report Bug" control:
const { traceId } = await tracker.submitTrace("Pay button did nothing", projectId)

// SPA route hook:
tracker.recordNavigation()

// teardown / kill switch:
tracker.destroy()
tracker.disable()
```

The SDK posts to a route in **your** app, and that route forwards to StepStitch with the
ingest token attached, so the token never reaches browser JavaScript:

<!-- doc-example:ingest-proxy-js -->
```js
// POST /api/stepstitch/ingest  — your server, same origin as your app
export async function POST(request) {
  return fetch(`${process.env.STEPSTITCH_HOST}/api/stepstitch/v1/session`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${process.env.STEPSTITCH_INGEST_TOKEN}`, // server-side only
    },
    body: await request.text(),
  })
}
```

[`examples/tiny-transfer`](https://github.com/CyKiller/stepstitch/tree/main/examples/tiny-transfer) is a complete runnable app with this
proxy and the red-to-green loop.

**Two tokens.** The ingest token lets your server send reports, and only that. The admin
token reads everything and belongs to the operator. For AI agents and CI, issue narrower
agent tokens (`repros` for an agent, `verify` for CI) from the console. Where each token
comes from, and what each one can do, is in [Operate and secure a host](https://github.com/CyKiller/stepstitch/blob/main/docs/operate.md#tokens).

**Point the tests at your app.** A report knows the route template, not your hostname.
Set `STEPSTITCH_APP_BASE_URL` (or pass `init --app-url`), or every generated test targets
`http://localhost:3000`. Generated tests carry a READY / NEEDS-CONFIG checklist that names
anything still missing. The full walk-through is [Getting started](https://github.com/CyKiller/stepstitch/blob/main/docs/getting-started.md).

### Bring your own UI

The console is one front end over a public HTTP API. To build another (a wall display, a
page in your portal, a chat bot):

- [Build your own console](https://github.com/CyKiller/stepstitch/blob/main/docs/build-your-own-console.md): the path, which token to use
  for what, and how to poll the events feed.
- [`docs/api/openapi.json`](https://github.com/CyKiller/stepstitch/blob/main/docs/api/openapi.json): every route, for a code generator. The
  [API reference](https://github.com/CyKiller/stepstitch/blob/main/docs/api-reference.md) is the same list for people.
- [`examples/headless-console`](https://github.com/CyKiller/stepstitch/blob/main/examples/headless-console/README.md): a working page and one
  script, with no build step.

## How it keeps data private

The browser SDK masks text, skips input values, and reduces URLs to route templates before
anything leaves the page. The host does not trust the browser: it scrubs every report again
before storage.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/data-flow-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/data-flow-light.svg">
  <img src="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/data-flow-light.svg" alt="Data flow: the browser SDK records routes, selectors, status codes and error types and posts them same-origin to your server route, which holds the ingest token and forwards them to the host scrubber; the scrubber redacts known patterns and drops forbidden keys before storage. Screens, typed values, page text, raw URLs, cookies, request bodies and headers are never captured: the SDK does not record them and the host drops them if sent.">
</picture>

The one piece of free text is the reporter's own description of the bug. The host scrubs
known patterns from it (card and account numbers, SSNs, emails, phone numbers, dates, long
IDs and URLs). A name or a street address matches no pattern, so a deployment profile can
turn free text off entirely. Each report stores a scrub report that says what was removed.
The client-side guarantees are tested in
[`tests/redaction-proof.test.ts`](https://github.com/CyKiller/stepstitch/blob/main/tests/redaction-proof.test.ts); the server side in
[`service/tests/test_scrubber.py`](https://github.com/CyKiller/stepstitch/blob/main/service/tests/test_scrubber.py). The details, profile by
profile, are in [Privacy posture and compliance detail](#privacy-posture-and-compliance-detail).

## What it proves

A fix counts as proven only when it is measured on both sides:

- **Red, then green.** The compiled test fails against the code with the bug and passes
  against the fix. A run that was assumed rather than measured records nothing.
- **5 runs.** The frozen test runs 5 times on each side, and every run must agree.
- **A hidden check.** A second check of the same steps, which the fixing agent never sees,
  must pass too, so a fix that only satisfies the visible assertions fails.
- **A signed proof.** The result is written as `fixproof.json`, an in-toto statement signed
  with Ed25519 that names the exact commit it tested.
- **Offline verification.** `stepstitch proof verify fixproof.json --policy <policy>`
  checks the signature and every binding on a laptop, with no network and no account.

In CI, a required check can refuse any pull request that does not carry a valid proof:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/fixproof-gate-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/fixproof-gate-light.svg">
  <img src="https://raw.githubusercontent.com/CyKiller/stepstitch/main/docs/images/fixproof-gate-light.svg" alt="The merge gate: a developer or agent freezes the test from the report and it fails 5 of 5; they commit the fix as commit A and ask the host to verify it; the test passes 5 of 5 and the hidden check passes, and the host signs fixproof.json naming commit A; commit B adds only fixproof.json; the required check, running pull_request_target with the gate and policy from the protected base, runs stepstitch proof gate HEAD; it passes when the proof is valid and its subject is HEAD^, and refuses the merge when code follows the proof, extra files appear, or the signature is bad.">
</picture>

The gate runs offline, with no secrets and no StepStitch host, and never runs code from the
pull request. Setup is in [the GitHub integration guide](https://github.com/CyKiller/stepstitch/blob/main/docs/integrations/github.md#fixproof-merge-gate-required-check);
how verdicts are derived is in [the verified-fix engine](https://github.com/CyKiller/stepstitch/blob/main/docs/integrations/verified-fix.md).

To check the whole loop from a clone, with no database and no network (Git, Node 20+ and
Python 3.10+; re-running writes an identical `demo/evidence-bundle.json`):

```bash
git clone https://github.com/CyKiller/stepstitch.git
cd stepstitch
python3 -m venv .venv
source .venv/bin/activate
pip install ./service
npm run demo
npm run smoke
```

On Windows (PowerShell), activate with `.venv\Scripts\Activate.ps1` instead. `npm run demo`
works the same in PowerShell and bash.

## How it compares

Several tools now capture a bug and some can turn it into a test. What none of the tools
below states in its docs is the step StepStitch is built around: the same frozen test,
measured failing before the fix and passing after it, recorded as a proof anyone can check
offline.

Checked against each vendor's own documentation on 13 December 2026. "Not stated" means
their docs do not say, not that the feature is missing. Corrections are welcome as an issue.

| | StepStitch | Jam | Sentry (Replay, Seer) | Replay.io | Momentic | PostHog (Replay) |
|---|---|---|---|---|---|---|
| What a bug report holds | Structure: which control, which page, status codes | Video, screenshots, console, network, typed input [¹](https://jam.dev/docs) | DOM replay, network, console, errors [²](https://docs.sentry.io/product/explore/session-replay/) | Full runtime recording [³](https://docs.replay.io/) | Its test agent's findings and screenshots [⁴](https://momentic.ai/docs/mo.md) | DOM replay; console and network on by default [⁵](https://posthog.com/docs/session-replay) |
| Text and input privacy by default | Off until consent; text masked unless an element opts in; inputs never read | Blurs detected sensitive fields [⁶](https://jam.dev/docs/auto-blur) | Masks all text and inputs [⁷](https://docs.sentry.io/platforms/javascript/session-replay/privacy/) | Not stated | Not stated | Inputs masked, text not masked [⁸](https://posthog.com/docs/session-replay/privacy) |
| Runnable test from a bug | Yes: Playwright, from the user's report | Yes: written by your coding agent [⁹](https://jam.dev/docs/turn-a-jam-into-a-test.md) | On request, through Autofix [¹⁰](https://docs.sentry.io/product/ai-in-sentry/seer/autofix/) | Not stated | Yes: Momentic YAML, from its agent's session [¹¹](https://momentic.ai/docs/mo/regression-tests.md) | Not stated |
| Same test measured failing, then passing | Yes: 5 of 5 each side, plus a hidden check | Intended; no recorded check stated | Not stated | Re-runs after a fix; a failing run first is not stated [¹²](https://docs.replay.io/basics/replay-qa/agent-integration) | Fails until fixed; a later pass is not stated | Not stated |
| Signed proof, checked offline | Yes: `fixproof.json` | Not stated | Not stated | Not stated | Not stated | Not stated |
| Self-host and license | Yes, Apache-2.0 | Not stated | Yes, FSL; Seer is not self-hostable [¹³](https://develop.sentry.dev/self-hosted/) | Not stated | Result viewer only [¹⁴](https://momentic.ai/docs/guides/reporting/self-hosted-result-viewer) | Hobby deploy, MIT, unsupported [¹⁵](https://posthog.com/docs/self-host) |
| Coding-agent access | MCP, read-only; an agent cannot grade its own fix | MCP [¹⁶](https://jam.dev/docs/jam-mcp.md) | MCP [¹⁷](https://mcp.sentry.dev/) | MCP | MCP [¹⁸](https://momentic.ai/docs/coding-agents/mcp-server) | MCP [¹⁹](https://posthog.com/docs/model-context-protocol) |

## Glossary

- **Failure**: one bug as the console sees it. Reports that share the same structural
  fingerprint are grouped into one failure, which moves through stages such as
  untriaged, reproduced and fixed.
- **Replayability**: a score from 0 to 1, with a grade from A to F and reasons, that says
  whether a report has enough structure to reproduce.
- **Agent packet**: everything a coding agent needs about one failure in one call: summary,
  replayability, privacy posture, diagnostics and the reproduction. It leaves out the hidden
  check, and the agent cannot record a verdict on its own fix.
- **Fix proof**: `fixproof.json`, the signed statement that one failure was fixed under one
  frozen test at one commit. It does not claim the program is correct in general.
- **Hidden check**: a second check of the same steps, kept from the fixing agent. A fix must
  pass it as well as the visible test.
- **Ingest token**: the credential your server uses to send reports. It never belongs in
  browser code.
- **Verify token**: an agent token with the `verify` scope, for CI. It can fetch a
  reproduction and post a result, and nothing else.

## Self-host and operate

StepStitch Local (`npx stepstitch start`) is for one machine. For a team, run the host with
Postgres. [DEPLOY.md](https://github.com/CyKiller/stepstitch/blob/main/docs/DEPLOY.md) covers the first install, OIDC sign-in, migrations and
deployment profiles; [Operate and secure a host](https://github.com/CyKiller/stepstitch/blob/main/docs/operate.md) covers tokens, retention,
the audit log and backups.

**Docker.** Brings up Postgres and the host with throwaway dev tokens. `-d` returns your
terminal once the containers are up (follow logs with `docker compose logs -f stepstitch`):

```bash
docker compose up --build -d
```

Open <http://localhost:8000/dashboard> and paste `dev-admin` when the console asks for a
token. To fill the board with a realistic failure (the script needs both variables):

```bash
STEPSTITCH_BASE_URL=http://localhost:8000 STEPSTITCH_INGEST_TOKEN=dev-ingest \
  node scripts/seed-demo-trace.mjs
```

To check the install (environment, host, database, both tokens, capture policy and
reproduction settings), run the diagnostic inside the container, where the configuration
lives. It never prints a secret, and `-T` lets the same line run from scripts and CI:

```bash
docker compose exec -T stepstitch stepstitch doctor
```

<details>
<summary>Without Docker (macOS and Linux, your own Postgres, two terminals)</summary>

uvicorn runs in the foreground and keeps the first terminal. `STEPSTITCH_APP_BASE_URL` is
where generated tests will point.

**Terminal 1: run the host.** Install, export the configuration, then leave it open:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install ./service
pip install -r server/requirements.txt
export DATABASE_URL=postgres://localhost/stepstitch
export STEPSTITCH_INGEST_TOKEN=dev-ingest
export STEPSTITCH_ADMIN_TOKEN=dev-admin
export STEPSTITCH_APP_BASE_URL=https://staging.your-app.example
uvicorn server.app:app --port 8000
```

**Terminal 2: check it with doctor.** A new shell has neither the venv nor the exports, and
doctor reads configuration only from its own environment:

```bash
source .venv/bin/activate
export DATABASE_URL=postgres://localhost/stepstitch
export STEPSTITCH_INGEST_TOKEN=dev-ingest
export STEPSTITCH_ADMIN_TOKEN=dev-admin
export STEPSTITCH_APP_BASE_URL=https://staging.your-app.example
stepstitch doctor
```

</details>

## Agents and MCP

StepStitch gives coding agents evidence; it does not plan or act on its own. `stepstitch mcp`
serves thirteen read-only or draft operations over the Model Context Protocol, including
`get_agent_packet`. A guard refuses to load the server if any operation is destructive, and
a test keeps the tool list equal to the OpenAPI pack and the live routes
([`service/tests/test_mcp_surface.py`](https://github.com/CyKiller/stepstitch/blob/main/service/tests/test_mcp_surface.py)).

`npx stepstitch start --connect claude` (or `codex`, `gemini`) starts the host, registers
StepStitch with that agent, and issues a token that can read evidence but cannot record a
verdict on its own fix. See [Connect a coding agent](https://github.com/CyKiller/stepstitch/blob/main/docs/connect-an-agent.md).

As of 2026-07-31, three platforms have been verified end to end, each with a real model
reading the packet and fixing a real bug; that is the date of the latest recorded run.
[Agent platforms](https://github.com/CyKiller/stepstitch/blob/main/docs/agent-platforms.md) lists every platform tried, with dates and
failures. Tenant clients such as Copilot Studio, Vertex and Bedrock have their own setup:
see [`copilot/MCP-SETUP.md`](https://github.com/CyKiller/stepstitch/blob/main/copilot/MCP-SETUP.md).

## Privacy posture and compliance detail

<details>
<summary>What the browser SDK records, and what it refuses</summary>

- Masks all text by default; a page opts an element in with `data-stepstitch-unmask`.
- Never captures input values; skips password, credit-card and `[data-sensitive]` fields.
- Blocks media and reduces URLs to route templates (`/accounts/:id`).
- Capture is off until `grantConsent()`, and honors Global Privacy Control and Do Not Track.
- `disable()` is a kill switch for incident response.

</details>

<details>
<summary>The server-side evidence layer</summary>

The `stepstitch_service` package ([`service/`](https://github.com/CyKiller/stepstitch/tree/main/service)) turns a reported session into
evidence for support and engineering. The host scrubs every report, whatever the SDK did.

- **Server-side scrubber.** Redacts SSNs, card and account numbers, phone numbers, emails,
  dates, long IDs and raw URLs from free text; re-templates routes; allowlists metadata; and
  drops forbidden keys (request and response bodies, console output, headers, cookies,
  screenshots, DOM). The per-report scrub report is returned on ingest and stored at
  `trace_metadata._scrub`.
- **Replayability score.** Every report carries a deterministic score, grade and warnings,
  and the compiled Playwright test leads with them.
- **Sanitized frontend diagnostics.** API failures and exceptions keep their structure
  (status, method, endpoint template, exception type, source path, line, build metadata).
  Raw logs, messages, stacks, headers, cookies, bodies, screenshots, page text, input values
  and full URLs stay out.
- **Deployment profiles.** `financial-services-enterprise` (default),
  `financial-services-strict` (deny by default: free text off, forbidden fields rejected
  with 422, labels masked, only operator-approved `data-testid` selectors and declared route
  templates accepted), `healthcare-strict` (free text dropped, forbidden keys rejected),
  `internal-enterprise` and `open-source-default`. A profile can only tighten the boundary.
- **Tenant fixture check.** `stepstitch policy verify fixtures.json` shows, before go-live,
  how the configured profile treats the payloads a tenant is worried about: rejected,
  dropped, redacted or accepted, per fixture. A financial pack ships in
  [`examples/policy/financial-fixtures.json`](https://github.com/CyKiller/stepstitch/blob/main/examples/policy/financial-fixtures.json).
- **Support drafts.** Flat, sanitized ServiceNow incident, Salesforce case and Genesys
  context drafts are built from a structure-only summary, never from raw footsteps or the
  user id. Direct writes to a system of record stay behind host governance.
- **Copilot-safe surface.** Read-only and draft endpoints plus an OpenAPI tool pack
  ([`copilot/`](https://github.com/CyKiller/stepstitch/tree/main/copilot)) for a Microsoft Copilot Studio agent, with no delete, retention,
  kill-switch, raw-read or direct-write operation. See [`copilot/SETUP.md`](https://github.com/CyKiller/stepstitch/blob/main/copilot/SETUP.md).
- **Compliance evidence.** [`COMPLIANCE-EVIDENCE.md`](https://github.com/CyKiller/stepstitch/blob/main/COMPLIANCE-EVIDENCE.md) is generated
  from the live scrub policy (`npm run evidence`), and a test keeps it equal to the code.

The frozen contracts are in [`contracts/stepstitch.md`](https://github.com/CyKiller/stepstitch/blob/main/contracts/stepstitch.md), and the
threat model is in [`docs/THREAT-MODEL.md`](https://github.com/CyKiller/stepstitch/blob/main/docs/THREAT-MODEL.md).

</details>

<details>
<summary>License and architecture boundary</summary>

Everything in this repository is Apache-2.0: the SDK, the privacy and reproduction engine,
the MCP connector and the ServiceNow, Salesforce and Genesys adapters. The adapter framework
(`integrations/base.py`: `TraceSummary`, `DraftAdapter`, `assert_flat`) is the public
extension point. A host injects adapters with `create_stepstitch_router(draft_adapters=...)`,
and anyone can add their own the same way ([docs/connectors.md](https://github.com/CyKiller/stepstitch/blob/main/docs/connectors.md)).

The core never imports a concrete adapter, and adapters only see the sanitized
`TraceSummary`. This is a layering rule, not a licensing one, enforced by
[`service/tests/test_open_core_boundary.py`](https://github.com/CyKiller/stepstitch/blob/main/service/tests/test_open_core_boundary.py) and
the import-linter contract in [`service/pyproject.toml`](https://github.com/CyKiller/stepstitch/blob/main/service/pyproject.toml). See
[`COMMERCIAL.md`](https://github.com/CyKiller/stepstitch/blob/main/COMMERCIAL.md) for the licensing statement.

</details>

## Develop

```bash
npm install
npm run type-check
npm test          # includes the redaction-proof gate
npm run build
```

[CONTRIBUTING.md](https://github.com/CyKiller/stepstitch/blob/main/CONTRIBUTING.md) has the full test matrix and the pull request checklist.
Security reports go to [SECURITY.md](https://github.com/CyKiller/stepstitch/blob/main/SECURITY.md), and releases follow
[docs/RELEASING.md](https://github.com/CyKiller/stepstitch/blob/main/docs/RELEASING.md).

## Documentation

The [docs index](https://github.com/CyKiller/stepstitch/blob/main/docs/README.md) lists every guide, grouped by job: trying it, connecting an
app, building on the API, operating and security, and contributing and releasing.
