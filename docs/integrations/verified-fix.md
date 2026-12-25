# Verified-Fix engine

StepStitch certifies that a candidate fix actually resolves a reproduced bug and remembers
it. StepStitch never runs code — your CI runs the deterministic repro and reports the
outcome; StepStitch derives the verdict and banks it in a regression corpus.

## Verdicts

`derive_verdict(pre_passed, post_passed)` — the pre-fix repro should FAIL (bug present), the
post-fix repro should PASS (bug gone):

| pre | post | verdict |
|---|---|---|
| passed | any | `not_reproduced` (invalid repro) |
| failed | (none) | `reproduced_unfixed` |
| failed | failed | `not_fixed` |
| failed | passed | `confirmed_fixed` (red->green) |

The CI referee then rules on the **report** (`referee_verdict`, same module). It can only take
a confirmation away, never grant one:

| Condition (first that applies wins) | Verdict |
|---|---|
| reported `script_sha256` differs from the spec StepStitch compiles for the trace now | `repro_mismatch` |
| `changed_test_paths` is non-empty | `tests_modified` |
| would-be `confirmed_fixed`, but the report lacks `script_sha256`, `template_version` (>= 3) or `changed_test_paths` | `unverified_template` |

`repro_mismatch` and `tests_modified` replace any outcome — the run is not evidence either way.
`unverified_template` replaces only `confirmed_fixed`; an old workflow's `not_fixed` or
`not_reproduced` still reads as before. **None of the three is ever a fix**: they are not in
the corpus default, not in Fix Memory (`match_verified_fixes` reads `confirmed_fixed` only),
never `execution_state: confirmed_fixed`, never the board's Fixed column, and the generated
workflow labels an issue `stepstitch:confirmed-fix` only when StepStitch answered
`confirmed_fixed`. On the board `unverified_template` reads as *reproduced* (the red half is as
good as it was); `repro_mismatch` and `tests_modified` move a shape nowhere, and a
`repro_mismatch` row is not even counted as a red run.

## Both halves are measured

`confirmed_fixed` requires a red run that actually happened. The shipped CI workflow
(`github_bridge/workflow.py`) is three jobs:

| Job | What it does |
|---|---|
| `red` | checks out `pre_ref` (default `HEAD^`), boots the app, runs the repro — expected to FAIL |
| `green` | checks out `fix_ref` (default the dispatched SHA), runs the same repro — expected to PASS |
| `report` | posts the two **measured** outcomes to `/verify` |

If either run does not reach an answer, `report` records **nothing** rather than guessing. A
half reaches an answer in two ways only: the test passed, or an assertion in it failed. A
timeout, an app that was not reachable, a browser that would not start and a spec that would
not load all exit with code 1 too, and none of them says the bug is present. (Template
version 2 read them all as a failing test, so a slow red half and a normal green half became
a confirmed fix.) The job log names the reason. A verdict resting on an assumed failure is not evidence — an earlier
version of this template hardcoded `pre_passed: false`, and it is the reason this section
exists.

## The fixing agent is not the referee

CI runs in the repository the fixing agent edits. Template version 1 downloaded the spec into
`tests/stepstitch/` and ran it under the repository's own `playwright.config`, so a fix branch
could edit the spec, add specs beside it, set `retries`/`testDir`, or edit the workflow, and
StepStitch would record `confirmed_fixed` anyway. Since version 2:

1. `GET /session/{id}/playwright` sends `X-StepStitch-Script-SHA256`: the sha256 of the exact
   UTF-8 bytes of `playwright_code` (`/playwright/download` carries the same header).
   Compilation is deterministic for a stored trace and its project repro config — the output
   carries no timestamps or nonces — so the header is stable across calls.
2. Each half downloads the spec into `$RUNNER_TEMP/stepstitch/` (outside every test directory
   of the repo), checks its sha256 against the header, and **fails the job** on a mismatch —
   so nothing is reported. It installs its own `@playwright/test` there and runs
   `npx playwright test --config $RUNNER_TEMP/stepstitch/playwright.config.js`, a config the
   workflow writes (`retries: 0`, `workers: 1`, `testDir` = that directory). The repo's
   Playwright config is never read.
3. `report` lists `git diff --name-only --no-renames <base>...<fix>` and keeps the tests, test config and
   CI files: anything under `tests/`, `test/`, `__tests__/`, `e2e/` (at any depth) or
   `.github/workflows/`, and files named `*.spec.*`, `*.test.*`, `playwright.config.*`,
   `vitest.config.*`, `jest.config.*`, `cypress.config.*`, `pytest.ini`, `conftest.py`
   (`CHANGED_TEST_PATH_ERE` in `github_bridge/workflow.py`). A deleted test counts, and so does one that was moved away.
4. `report` refuses to post if the two halves ran different specs, and otherwise sends
   `script_sha256`, `changed_test_paths` and `template_version` with the measured outcomes.
5. `/verify` recompiles the spec and applies the referee table above.

**Existing workflows must be regenerated.** A copy from before template version 3 keeps working —
`/verify` still answers 200 and records the outcome — but a red->green from it is recorded as
`unverified_template`, never `confirmed_fixed`. The same holds for any hand-rolled CI report
that does not send the three referee fields (the console's copy-paste snippet included).

A changed repro config between the CI fetch and the report also produces `repro_mismatch`:
the spec CI ran is no longer the one StepStitch would compile. Re-run the workflow.

What the referee does **not** cover: the application itself (that is what the fix changes),
dependency manifests, and the workflow file the dispatch runs from — a fix that edits
`.github/workflows/` is reported as `tests_modified`, but only if the workflow that reports is
still honest. The local `freeze` -> `verify-fix` path (the host runs the frozen bytes itself,
grade `measured`) does not depend on the customer's CI at all and is where FixProof exports
come from.

## The CI credential

CI authenticates with a **`verify`-scoped agent token**, issued from the console's Agents tab
— not the admin token. That scope permits only these calls (the rule table is in
`host/agents.py`):

- `GET  /session/{id}/playwright` — fetch the reproduction to run
- `POST /session/{id}/verify` — post the measured outcome
- `GET  /session/{id}/fixproof` and `/fixproof/download` — read the FixProof statement it
  just earned
- `POST /session/{id}/links` and `PUT /links/{link_id}` — add or change the links from a
  failure to its tickets and pull requests, only on traces this token itself verified

Everything else (summaries, drafts, corpus, other evidence reads, delivery, admin) is refused
with 403. No read tier can write a verdict. Set it as the `STEPSTITCH_VERIFY_TOKEN`
repository secret.

The host checks scoped agent tokens in both auth modes, shared admin token and OIDC sign-in
alike.

## Endpoints (audited)

The admin can call all of them; which agent scopes reach which route is in the
[API reference](../api-reference.md).

- `POST /stepstitch/v1/session/{id}/verify` — body
  `{ "pre_passed": bool, "post_passed": bool|null, "fix_ref": "...", "run_url": "...",
  "base_commit": "<40-hex>", "fixed_commit": "<40-hex>", "script_sha256": "<64-hex>",
  "changed_test_paths": ["..."], "template_version": 3 }` -> stores the derived verdict and
  answers with it plus a `referee` object (`outcome_verdict`, `expected_script_sha256`, and the
  reported fields). Everything after `post_passed` is optional; see the referee table for what
  omitting the last three costs. The verification table has no column for the referee fields,
  so they are kept in the `stepstitch.verify` audit row. (Your CI calls this; the StepStitch
  repro workflow does it for you.)
- `GET /stepstitch/v1/session/{id}/verifications` — all verdicts for a trace.
- `GET /stepstitch/v1/corpus?verdict=confirmed_fixed&limit=50` — the regression corpus. Any
  verdict above is a valid filter (e.g. `verdict=tests_modified` lists fixes that touched their
  own tests).

## Why it matters

Only an **executable** repro can certify a fix red->green — a session recording cannot. The
corpus compounds: every reproduced failure + its certified fix becomes permanent regression
evidence, and StepStitch is the neutral verifier regardless of which agent wrote the fix.
