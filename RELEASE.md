# StepStitch — Release & Supply-Chain Runbook

This is the §5b vendor-sign-off procedure. A regulated tenant runs a vendor security
review before any third-party JS touches a customer-facing app; this runbook produces
the artifacts that review signs against: a **reproducible build**, an **SBOM**, an
**SRI hash**, and a **signed, provenance-bearing release**.

## Release flow (human-approved at two points)

Automation prepares everything; publication requires two deliberate human acts:

1. **Commit** with [Conventional Commits](https://www.conventionalcommits.org/)
   (`feat:`, `fix:`, …). On push to `main`, **release-please** opens/updates a release PR
   that bumps the three version locations in lockstep — `package.json`, `src/tracker.ts`,
   `service/pyproject.toml` (each carries an `x-release-please-version` annotation) — and
   updates `CHANGELOG.md`.
2. **Merge the release PR.** This only writes versions + changelog. It does **not** tag
   or release anything (`skip-github-release`).
3. **Cut the release (human act #1).** Dispatch **`release-cut.yml`** with the version.
   It refuses a version that doesn't match `main`, creates the `vX.Y.Z` tag + GitHub
   Release from the CHANGELOG, records who cut it in the run summary, and labels the
   release PR `autorelease: tagged` so release-please can open the next one. Straight
   after the tag it starts a **`.github/workflows/release.yml`** run for the version it
   just cut — no second dispatch to remember. (Started as a run of its own, never called
   as a reusable workflow: npm's trusted publishing checks the calling workflow's file
   and PyPI cannot trust a reusable one, so `release.yml` must be the workflow that runs.)
4. **Approve publication (human act #2).** The publish jobs sit behind the protected
   **`release` environment** and park until CyKiller approves the run in the GitHub UI —
   no matter how the workflow was triggered. Once approved it runs all gates, then:
   - `npm publish --provenance --access public` (`@stepstitch/tracker` and the
     `stepstitch` launcher in `packages/cli-shim`),
   - `python -m build` + PyPI publish (`stepstitch-service`),
   - multi-arch Docker build + push to GHCR (`stepstitch-api`, `stepstitch-mcp`),
   - attaches `sbom.cdx.json` + the SRI hash to the release.

A stray tag pushed by hand still parks at the environment approval — nothing can reach
npm, PyPI, or GHCR without an explicit approval by CyKiller.

**Registry credentials: none.** npm and PyPI are reached with **trusted publishing
(OIDC)** — the run mints a short-lived identity token, each registry verifies it against
a publisher configured once in its own UI, and nothing is stored in GitHub. `NPM_TOKEN`
and `PYPI_API_TOKEN` are no longer read. The one-time setup (owner, repo,
`release.yml`, environment `release`, once per npm package) is written out above the
`npm` job in `.github/workflows/release.yml`. GHCR uses the built-in `GITHUB_TOKEN`.
Optional secret: `RAILWAY_TOKEN` for staging/preview deploys.

A publish without its trusted publisher configured now **fails**. That is on purpose:
the token-gated steps it replaces skipped cleanly when a secret was absent, which is how
v0.13.0 and v0.14.0 reported green while reaching no registry at all.

The manual runbook below remains valid as a fallback / for the regulated vendor sign-off.

## Invariants (must hold every release)

- **Zero runtime dependencies.** `package.json` `dependencies` is `{}`. `npm run sbom`
  hard-fails if anything appears there. This keeps the SBOM a single component and the
  CVE surface to our own code.
- **Strict-CSP clean.** The SDK runs with no `unsafe-eval` and no `unsafe-inline`; it is
  nonce/SRI-friendly. It must pass a stricter CSP than the host app's own.
- **Deterministic output.** `npm run build` is `tsc` only — same input, same `dist/`.
- **Playwright is pinned exactly** (`@playwright/test` with no caret, root and
  `examples/tiny-transfer`, lockfiles committed, CI installs with `npm ci`). The runner
  bakes the Chromium build into the frozen-repro **execution envelope digest**
  (`service/stepstitch_service/runner.py`), so an unpinned browser bump would silently
  invalidate every frozen reproduction with an envelope-mismatch refusal. **Bumping the
  pin is a deliberate act:** update both `package.json`s + both lockfiles together, and
  expect operators to re-freeze (`POST /admin/session/{id}/freeze`) any reproduction
  they still need to verify against — the old frozen rows refuse to run under a new
  browser build by design.

## Release steps

```bash
# 1. Bump versions in lockstep:
#    - package.json            "version"
#    - src/tracker.ts          SDK_VERSION
#    - service/pyproject.toml  version
#    Update contracts/stepstitch.md "Version" + this file's examples if needed.

# 2. Stamp provenance, build, and emit the SBOM:
npm ci
npm run release            # = stamp-build (git short SHA → BUILD_HASH) + tsc + SBOM

# 3. Verify gates are green:
npm run type-check
npm test                   # unit + redaction-proof (the compliance-proving suite)
npm run smoke              # regenerate demo bundle + assert no forbidden field survives
npm run test:e2e-proof     # compiles a trace and runs the output in Chromium (§7)
(cd service && PYTHONPATH=. pytest tests -q)

# 4. Compute the Subresource Integrity hash for the published ESM bundle:
cat dist/index.js | openssl dgst -sha384 -binary | openssl base64 -A
#    Publish as:  integrity="sha384-<output>"
#    The tenant pins this exact hash in their <script> / import map.

# 5. Tag and sign the release artifact:
git tag -s v<x.y.z> -m "StepStitch v<x.y.z>"
#    Optionally attach a cosign signature + the SBOM to the GitHub release:
#      cosign sign-blob --yes dist/index.js > dist/index.js.sig
#    npm publishes carry provenance attestation:
#      npm publish --provenance --access restricted
```

## Publish-ready checklist (one screen)

Run before tagging. Every box maps to a command above; nothing publishes until the tag
workflow runs (or you run the manual publish lines).

- [ ] Versions bumped in lockstep (`package.json`, `src/tracker.ts`, `service/pyproject.toml`).
- [ ] `npm run type-check` clean.
- [ ] `npm test` green (SDK + redaction-proof).
- [ ] `npm run smoke` green (demo bundle regenerated; privacy gate holds).
- [ ] `npm run release-gate:evidence` green (repro eval + compliance drift + golden path).
- [ ] `(cd service && PYTHONPATH=. pytest tests -q)` green.
- [ ] `(cd web && npm run build && npm test)` green.
- [ ] `npm run evidence` regenerated `COMPLIANCE-EVIDENCE.md` with no diff.
- [ ] `.env.example` still lists every consumed variable.

Exact publish commands (run only when credentials are configured — see "Required repository
secrets" above; the tag workflow does this automatically):

```bash
npm publish --provenance --access public        # @stepstitch/tracker
(cd service && python -m build && twine upload dist/*)   # stepstitch-service → PyPI
docker build -f Dockerfile     -t <registry>/stepstitch-api:vX.Y.Z .   # ingest host
docker build -f service/Dockerfile.mcp -t <registry>/stepstitch-mcp:vX.Y.Z .  # MCP connector
```

## Artifacts handed to the tenant security review

| Artifact | File | Purpose |
|---|---|---|
| SBOM (CycloneDX 1.5) | `sbom.cdx.json` | Bill of materials — proves zero deps |
| SRI hash | from step 4 | Pin an exact, verified bundle |
| Signed tag / blob sig | `v<x.y.z>` / `*.sig` | Tamper-evident provenance |
| Build hash in traces | `metadata.sdk_build` | Tie a stored trace to an exact build |
| Redaction-proof suite | `tests/redaction-proof.test.ts` | Proves NPI never egresses (client) |
| Server-side scrub suite | `service/tests/test_scrubber.py` | Proves NPI never persists (server) |
| Compliance evidence | `COMPLIANCE-EVIDENCE.md` | Capture/never-capture matrix from live policy (`npm run evidence`) |
| Incident-response boundary | `INCIDENT-RESPONSE.md` | Kill switch + service-provider boundary |

## Reference integration re-vendor

The reference app pins the **compiled** SDK and the service `.py` under `lib/vendor/` and
`services/vendor/`. After cutting a release, regenerate those per the `VENDOR.md` in
each location and bump the recorded version.
