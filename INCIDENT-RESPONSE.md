# StepStitch — Incident Response Notes (for the operator)

StepStitch is **self-hosted**: the SDK runs in the operator's own front-ends and posts only
to the operator's own ingestion endpoint. The StepStitch project receives no trace data
from a self-hosted deployment. These notes are written to drop into an operator's own
incident response program.

## Data boundary

- **Operator-controlled:** the SDK bundle, the ingestion service, the `stepstitch_traces`
  store, and the access-audit log — all inside the operator's own environment.
- **The StepStitch project:** receives no trace data from a self-hosted deployment. Whether
  any notification rule applies to an incident, and to whom, is a question for the
  operator's own counsel.

## What a trace can and cannot contain

By design (see `contracts/stepstitch.md`), a trace holds structural selectors, route
templates, and masked labels. It does **not** hold input values, account/SSN/balance
text, media, or raw URLs. A compromise of the trace store therefore exposes minimal
NPI — but the operator should still treat it as containing user-correlated metadata
(`user_id`, `user_agent`, IP at the edge) and assess accordingly.

## Runbook — first actions

1. **Kill capture (org-wide):** the router takes a `capture_enabled` callable
   (`create_stepstitch_router(capture_enabled=...)`); when it returns false, or raises,
   the ingestion endpoint refuses every `POST /session` with 503. A host that mounts the
   router itself can back that callable with a config flag and flip it without a
   redeploy. The bundled host in `server/` does not wire one; there, stop capture by
   rotating `STEPSTITCH_INGEST_TOKEN` or blocking the ingest route at your proxy.
   Optionally also call `tracker.disable()` in the shipped bundle to stop a single
   browser instance.
2. **Preserve the access-audit log** (5-year retention store) — it is the forensic
   record of who read which trace.
3. **Scope the exposure** using the access-audit log + trace metadata.
4. **Notify** as the operator's own program and counsel require.
5. **Recover:** rotate ingestion credentials, purge affected trace bodies
   (`DELETE /stepstitch/v1/session/by-user/{id}` for a subject, or
   `POST /stepstitch/v1/maintenance/purge-expired` for expired bodies — both audit-logged;
   the bundled host serves these under `/api`), redeploy a fresh signed SDK build (verify
   the SRI hash from `RELEASE.md` against `dist/index.js`).

## Supporting controls

- **Kill switch:** server-side `capture_enabled` callable (503s ingestion org-wide, fails
  safe) + SDK `disable()` per instance.
- **Audit trail:** every operator read of a trace writes a tamper-evident access event.
- **Split retention:** short-lived trace bodies (`purge_expired_traces` cleanup path);
  5-year audit records on a separate clock.
- **Supply chain:** SDK ships with an SRI hash, signed artifact, and SBOM
  (`sbom.cdx.json`) so the operator pins an exact verified build; `SDK_VERSION` + the
  stamped `BUILD_HASH` are embedded in trace metadata (`sdk_build`) for forensics. See
  `RELEASE.md` for the full procedure.
