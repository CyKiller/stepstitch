# StepStitch docs

One line per guide, grouped by what you are trying to do. New here? Start with
[Getting started](getting-started.md).

## Trying it

- [Getting started](getting-started.md): the guided demo (`npx stepstitch start --demo`, 0.15.0 or later), then the path from the SDK to a compiled test.
- [The offline demo](../demo/README.md): `npm run demo` writes the red-to-green evidence bundle from the real service modules, with no database or network.
- [Benchmark: 30 failure shapes](benchmark.md): API errors, client exceptions and long flows, measured in CI on every commit.
- [Benchmark: what the SDK costs a page](benchmark-sdk-overhead.md): script time, memory and capture size, next to a DOM recorder.

## Connecting an app

- [Getting started, the guided path](getting-started.md#the-guided-path): `npx stepstitch init` writes the proxy and tracker wiring for your framework.
- [Web app reference integration](../examples/web-app-integration/README.md): the SDK and reporter mounted in a Next.js host app.
- [Tiny transfer example](../examples/tiny-transfer): a complete runnable app with the ingest proxy and the red-to-green loop.
- [Connect a coding agent](connect-an-agent.md): `npx stepstitch start --connect claude` (or `codex`, `gemini`) registers your agent with a least-privilege token.
- [Agent platforms](agent-platforms.md): which agent platforms were actually run, on what date, and what failed.
- [Agent networks](AGENTS.md): the MCP tools and function specs for any agent network.
- [Verified-fix engine](integrations/verified-fix.md): how CI reports a measured red and green run and how the verdict is derived.
- [GitHub repair loop and FixProof merge gate](integrations/github.md): the CI workflow, the proof-only commit and the required check.
- [ServiceNow](integrations/servicenow.md) and [Salesforce](integrations/salesforce.md): sanitized drafts for a system of record, and the optional governed direct write.
- [Copilot Studio setup](../copilot/SETUP.md) and [MCP setup for tenant clients](../copilot/MCP-SETUP.md): the read-only tool pack for a Microsoft Copilot Studio agent.

## Building on the API

- [API reference](api-reference.md): every route, its credential, its agent scopes and its errors.
- [`api/openapi.json`](api/openapi.json): the same list for a code generator.
- [Build your own console](build-your-own-console.md): which token to use for what, the events feed and same-origin serving.
- [Headless console example](../examples/headless-console/README.md): a working page and one script, with no build step.
- [Building a connector](connectors.md): the public `DraftAdapter` framework and its conformance kit.
- [Evidence attestation](evidence-attestation.md): signed evidence anyone can verify without an account.
- [Fix Memory](fix-memory.md): match a new bug against fixes already proven.
- [Fragility Radar](fragility-radar.md): predict which steps will break and shrink a report to its failing path.
- [Wire contract](../contracts/stepstitch.md): the frozen contracts between the SDK, the service and a host.

## Operating and security

- [Deploy](DEPLOY.md): StepStitch Local, the ingest host on Docker or Railway, OIDC sign-in, migrations and deployment profiles.
- [Operate and secure a host](operate.md): tokens, retention and purge, the audit log, erasure and backups.
- [Threat model](THREAT-MODEL.md): what the SDK, the engine, the agent surface and the host defend against.
- [Compliance evidence](../COMPLIANCE-EVIDENCE.md): the capture and never-capture matrix, generated from the live scrub policy.
- [Incident response](../INCIDENT-RESPONSE.md): the kill switch and the self-host incident boundary.
- [Financial-services pilot](targets/financial-services-pilot.md) and [support pack](targets/financial-services-support.md): deploying for a regulated support environment.
- [Financial release readiness](FINANCIAL-RELEASE-READINESS.md): the observed evidence behind the privacy claims, and the wording that was removed.
- [Security policy](../SECURITY.md): how to report a vulnerability.

## Contributing and releasing

- [Contributing](../CONTRIBUTING.md): the test matrix, the layering rule and the pull request checklist.
- [Governance](../GOVERNANCE.md) and [code of conduct](../CODE_OF_CONDUCT.md).
- [Status](STATUS.md): the gates, the test counts and what each claim is proven by.
- [Releasing](RELEASING.md): how a version is tagged, published and checked from the registries.
- [Release and supply chain](../RELEASE.md): the SBOM, the SRI hash, provenance and the vendor review artifacts.
- [Installer decision](installer-decision.md): why `npx stepstitch` runs the engine through uv.
- [Changelog](../CHANGELOG.md).

The console has four front pages: Engineering, Support, Security and Leadership. Switch with
"View as" in the sidebar; [Getting started](getting-started.md#the-console-front-pages) says
what each is for.
