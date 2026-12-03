# Security Policy

StepStitch handles a privacy-critical boundary (it must never persist or expose NPI), so
security reports are taken seriously.

## Supported versions

| Version | Supported |
| ------- | --------- |
| 0.15.x  | Yes: security fixes are released for this line |
| Older than 0.15 | No: please upgrade to the latest 0.15.x release before reporting or relying on a fix |

Only the latest release on the supported line receives fixes. If you are on an older
version, upgrade first.

## Reporting a vulnerability

**Please do not open a public GitHub issue for security vulnerabilities.**

The primary channel is GitHub's **private vulnerability reporting**: open the repository's
**Security** tab, choose **Report a vulnerability**, and fill in the form. This creates a
private advisory that only you and the maintainer can see.

If you cannot use GitHub, email the maintainer instead: **cykiller@msn.com** with subject
`SECURITY: StepStitch`.

Please include: affected version/commit, a description, reproduction steps, and the impact
(especially any path that could cause NPI to be captured, stored, logged, or returned).

## What to expect

- **Acknowledgement:** within 3 business days.
- **Triage + severity assessment:** within 7 business days.
- **Fix / coordinated disclosure:** timeline shared after triage; we'll credit you unless you
  prefer to remain anonymous.

## Scope highlights

High-priority classes of issue for StepStitch:

- Any way the SDK or service captures, stores, logs, or returns input values, page text,
  screenshots, raw URLs, request/response bodies, headers, cookies, stack traces, or the
  free-text explanation.
- Any way the scrubber (`service/stepstitch_service/scrubber.py`) can be bypassed.
- Any way a destructive or direct-write operation becomes reachable from the MCP / Copilot
  agent surface.
- Auth/audit bypass on admin endpoints.

## Operational security

Self-host incident-response guidance (kill switch, retention purge, forensics) lives in
[INCIDENT-RESPONSE.md](INCIDENT-RESPONSE.md). Supply-chain posture (SBOM, SRI, signed tags)
is described in [RELEASE.md](RELEASE.md).
