# StepStitch API reference

This is the HTTP API of a StepStitch host, written from the code in `service/stepstitch_service/router.py`, the host in `service/stepstitch_service/host/host.py` and the agent scope table in `service/stepstitch_service/host/agents.py`.

Two files go with this page:

- `docs/api/openapi.json` is generated from the router by `scripts/build_api_reference.py`. It lists every path, method, parameter and request body of the public v1 API. It also carries the auth: one bearer scheme, and on each operation the credential the route asks for (`x-stepstitch-credential`), the agent scopes it lets through (`x-stepstitch-agent-scopes`) and a `security` entry. A client generated from the file can tell which token each call needs.
- `service/tests/test_api_reference.py` fails when that file no longer matches the router (including the credential and agent scopes of each route), when a route has no row on this page, and when the credential or the agent scopes stated here differ from the code.

This is not the same file as `copilot/openapi-v2.json`. That one is the 13-path contract an agent platform imports, and it has its own drift guard.

The generated file describes parameters, request bodies and auth. It does not describe response bodies, because the handlers return plain dictionaries. The body of the two link routes shows as an open object there; the field rules are on this page, and a test checks them against the link code. The response examples on this page come from running the router over a real SQLite store. Ids and times in them are made up.

## Base path and credentials

Every route in the v1 router sits under `/api/stepstitch/v1`. The paths below leave that prefix off. Send `Authorization: Bearer <token>`.

| Credential | What it is |
| --- | --- |
| ingest | The ingest bearer token the SDK uses. In the shared-token host the admin token is accepted wherever the ingest token is. |
| admin | The admin bearer token. With OIDC sign-in it is a token whose roles pass the operator check. |
| destructive admin | The admin token in the shared-token host. With OIDC sign-in it needs an admin role, not only an operator role. |
| agent token | A named token that starts with `ssa_`, made by `POST /admin/agents`. Each has one scope. |

An agent token is checked against a fixed scope table before the route runs, and anything not in the table is refused with 403. The table has a ladder and one scope outside it:

- `summaries` can list reports and read structural summaries.
- `repros` adds the Playwright reproduction and the reads that contain or describe it.
- `drafts` adds the export drafts.
- `verify` is not on the ladder. It is the CI credential: it can fetch a reproduction, report an outcome, write links to traces it verified, and read the proof when one exists. A proof needs a frozen reproduction, which only StepStitch Local records. A `drafts` agent cannot write a verdict, and a `verify` agent cannot draft.
- `none` is a registered agent with no access.

In the tables below, the second column lists every scope the table lets through. `none` there means an agent token is always refused. The test compares that column to `scope_allows`, so it cannot go stale.

Everything an agent receives as JSON passes the host's outbound guard. On most routes the guard can redact values and adds two keys to the body, `_egress` and `_provenance`, so code that reads these responses should ignore keys it does not know. The signed documents (attestation and FixProof) are only scanned: they leave exactly as signed, and the header `X-StepStitch-Egress` reports what the scan found.

## Errors

| Status | Meaning |
| --- | --- |
| 400 | A cursor or an id in a form the route does not accept. Also a `deliver` target that has no draft or no writer, and a scope `POST /admin/agents` does not know. |
| 401 | The credential is missing or wrong. |
| 403 | An agent scope the table does not allow, or an agent writing a link on a trace it did not verify. With OIDC sign-in, also a valid token that lacks the role the route needs. |
| 404 | The trace, link or shape does not exist. Also returned by routes that are switched off on this host (see delivery below). |
| 409 | The proof cannot be made yet. On a deployed host the FixProof routes always answer this (see Proof). Also `POST /admin/agents` with a name an active agent already holds. |
| 413 | `POST /session` only: a report larger than the ingest size cap (256 KiB unless the host sets another). |
| 422 | The body failed validation or the scrub policy refused it. |
| 429 | `POST /session` only: too many reports. The reply carries a `Retry-After` header. The defaults are 60 a minute per client and 600 a minute in all. |
| 502 | `deliver` with `dry_run=false`: the receiving system refused or failed. |
| 503 | The database needs a migration before links can be saved. Also, on a host that embeds the router with its own capture kill switch, `POST /session` answers 503 while capture is switched off. The shipped host has no such switch. |

## Reports

A report is what the SDK sends when a user says something broke. The server scrubs it before it is stored. A report holds at most 500 footsteps. A footstep type is one of `navigation`, `click`, `input`, `api_error` and `exception`. A key the schema does not list is refused.

| Route | Credential | Agent scopes | What it does |
| --- | --- | --- | --- |
| `POST /session` | ingest | none | Store one report. Returns the new trace id and the scrub report. |
| `GET /sessions` | admin | summaries, repros, drafts | List reports, newest first. Query: `user_id`, `project_id`, `limit` (1 to 200, default 50). An agent gets `has_explanation` instead of `user_id` and `explanation`, and is refused with 403 if it sends `user_id`. |
| `GET /session/{trace_id}` | admin | none | One stored report, with its footsteps and replayability score. |

Response of `POST /session`:

```json
{
  "status": "ok",
  "trace_id": "11111111-1111-4111-8111-111111111111",
  "scrub": {
    "scrub_status": "clean",
    "scrubbed_fields": [],
    "policy": "financial-services-enterprise",
    "policy_sha256": "sha256:0fcf58488f228773e794384a9869b09c25f3130706a35cdd3425247edba3c4f4",
    "detector_set_sha256": "sha256:d1ad815d47ab7b6fe2b992591c551dcb0407d42ead4600267e01fe8a2fbc8274",
    "kinds": {}
  }
}
```

Response of `GET /sessions` with the admin token:

```json
{
  "status": "ok",
  "sessions": [
    {
      "trace_id": "11111111-1111-4111-8111-111111111111",
      "app_id": "checkout-web",
      "project_id": "proj-1",
      "created_at": "2026-12-03T09:00:00+00:00",
      "user_id": "ingest-client",
      "explanation": "The pay button does nothing"
    }
  ]
}
```

## Failures

A failure shape groups reports that broke in the same way, so forty reports of one bug are one row. Shapes carry a stage: `untriaged`, `known_shape`, `repro_invalid`, `reproduced`, `fix_failed` or `fixed`.

| Route | Credential | Agent scopes | What it does |
| --- | --- | --- | --- |
| `GET /shapes` | admin | none | All shapes, the board by stage, and the overview numbers. Query: `limit` (1 to 1000, default 200), `app` (only shapes with a report from that app id), `weeks` (1 to 26, default 8, the span of the leadership figures). |
| `GET /shapes/{shape_id}` | admin | none | One shape. Query: `limit` (1 to 1000, default 200), the number of recent reports clustered. |
| `GET /corpus` | admin | summaries, repros, drafts | Verifications with one verdict, newest first. Query: `verdict` (default `confirmed_fixed`; an unknown verdict is a 422), `limit` (1 to 500, default 50). |
| `GET /session/{trace_id}/similar-fixes` | admin | summaries, repros, drafts | Earlier fixes of the same shape. Only fixes StepStitch measured are offered. Query: `limit` (1 to 50, default 5). |
| `GET /correlation/{correlation_id}/summary` | admin | summaries, repros, drafts | Look a report up from a ticket. The id must be `stepstitch:` followed by the trace id, or the answer is 400. |

Response of `GET /shapes?app=checkout-web`, shortened to the keys that matter most. The real shape object has more keys, and the response also has `board` and `overview`:

```json
{
  "status": "ok",
  "stages": ["untriaged", "known_shape", "repro_invalid", "reproduced", "fix_failed", "fixed"],
  "shapes": [
    {
      "shape_id": "shp_b79cb930056f40ad",
      "fingerprint": {
        "route": "/cart",
        "diagnostic_type": "api_error",
        "failing_status": 500,
        "exception_type": null,
        "diagnostic_endpoint": "/api/pay",
        "terminal_selector": "[data-testid=\"pay\"]"
      },
      "plain_summary": "Cart: the server errored after Pay",
      "occurrences": 1,
      "trace_ids": ["11111111-1111-4111-8111-111111111111"],
      "stage": "reproduced",
      "apps": [{"id": "checkout-web", "name": "checkout-web", "count": 1}],
      "newest_link": {
        "kind": "pull_request",
        "label": "Fix pay button",
        "url": "https://git.example.test/pr/12",
        "status": "closed"
      }
    }
  ]
}
```

## Evidence

Evidence is what StepStitch can say about one report without sending the report anywhere. The `repros` scope and above can read the reproduction itself, because it is code generated from the report.

| Route | Credential | Agent scopes | What it does |
| --- | --- | --- | --- |
| `GET /session/{trace_id}/replayability` | admin | summaries, repros, drafts | How replayable the report is: a score, a grade and the reasons. |
| `GET /session/{trace_id}/summary` | admin | summaries, repros, drafts | A structural summary: route, headline, status code, endpoint. |
| `GET /session/{trace_id}/diagnostic-summary` | admin | summaries, repros, drafts | The summary with a recommended next step and a list of what is never included. |
| `GET /session/{trace_id}/privacy-posture` | admin | summaries, repros, drafts | The scrub policy applied to this report and what it did. |
| `GET /session/{trace_id}/attestation` | admin | summaries, repros, drafts | A hashed evidence bundle for the report. It is signed only if the host holds a signing key. |
| `GET /session/{trace_id}/attestation/download` | admin | none | The same bundle as a file. |
| `POST /attestation/verify` | admin | none | Check a bundle handed back. A bundle that was changed is refused with 422. It reads nothing from the store. |
| `GET /session/{trace_id}/agent-packet` | admin | repros, drafts | Summary, replayability, privacy posture, diagnostic and reproduction in one call. |
| `GET /session/{trace_id}/playwright` | admin | repros, drafts, verify | The reproduction as JSON. The response carries the header `X-StepStitch-Script-SHA256`. |
| `GET /session/{trace_id}/playwright/download` | admin | none | The reproduction as a `.spec.ts` file, with the same header. |
| `GET /session/{trace_id}/fragility` | admin | repros, drafts | How likely each interactive step is to break. |
| `GET /session/{trace_id}/minimal-repro` | admin | repros, drafts | A shorter reproduction and how much shorter. |

Response of `GET /session/{trace_id}/summary`:

```json
{
  "status": "ok",
  "summary": {
    "trace_id": "11111111-1111-4111-8111-111111111111",
    "route": "/cart",
    "headline": "User-reported issue: HTTP 500 on /cart",
    "replayability_score": 1.0,
    "replayability_grade": "A",
    "privacy_status": "server-scrubbed, structural fields only",
    "step_count": 3,
    "failing_status": 500,
    "exception_type": null,
    "diagnostic_type": "api_error",
    "diagnostic_endpoint": "/api/pay",
    "project_id": "proj-1"
  }
}
```

Response of `GET /session/{trace_id}/playwright`, with the test body shortened:

```json
{
  "status": "ok",
  "trace_id": "11111111-1111-4111-8111-111111111111",
  "playwright_code": "import { test, expect } from '@playwright/test';\n\n// StepStitch autogenerated reproduction\n\ntest('StepStitch reproduction', async ({ page }) => {\n  await page.goto('https://app.example.test/cart');\n  await page.locator('[data-testid=\"pay\"]').click();\n});\n"
}
```

The test is compiled from the stored report every time it is requested. The compile settings come from `PUT /admin/config/repro`.

## Drafts and delivery

Drafts are tickets and cases built from the sanitized summary. Nothing is sent by the preview routes. Direct delivery and the GitHub routes exist only when the host was given writers or a GitHub bridge, and answer 404 otherwise. Delivery and the GitHub routes are not agent tools. The two export previews are, for the `drafts` scope.

| Route | Credential | Agent scopes | What it does |
| --- | --- | --- | --- |
| `POST /session/{trace_id}/export-preview` | admin | drafts | One draft per configured system-of-record adapter. |
| `POST /session/{trace_id}/financial-services-export-preview` | admin | drafts | The same drafts, labelled with the financial-services support pack. |
| `POST /session/{trace_id}/deliver` | destructive admin | none | Send the drafts. Body: `approved_by`, `idempotency_key`, optional `targets`. Query: `dry_run` (default true). A dry run returns what would be sent and sends nothing. |
| `POST /session/{trace_id}/github/issue` | admin | none | Open a GitHub issue from the summary. Body: `approved_by`. |
| `POST /session/{trace_id}/github/pr` | admin | none | Open a pull request. Body: `approved_by`, `idempotency_key`. Query: `dry_run` (default true). |

## Proof

Proof is the measured claim that a reproduction failed before a change and passed after it. CI posts the outcome, and StepStitch recompiles the reproduction and checks the hash CI says it ran.

| Route | Credential | Agent scopes | What it does |
| --- | --- | --- | --- |
| `POST /session/{trace_id}/verify` | admin | verify | Record an outcome. Body: `pre_passed` (required), `post_passed`, `fix_ref`, `run_url`, `base_commit`, `fixed_commit`, `script_sha256`, `changed_test_paths`, `template_version`. |
| `GET /session/{trace_id}/verifications` | admin | none | Every verification recorded for the report, newest first. |
| `GET /session/{trace_id}/fixproof` | admin | summaries, repros, drafts, verify | The FixProof statement for the report. It answers 409 until a verification names a full 40-character `fixed_commit`. It also needs a frozen reproduction, and only StepStitch Local records one. On a deployed host it always answers 409. |
| `GET /session/{trace_id}/fixproof/download` | admin | summaries, repros, drafts, verify | The same statement as a file. The same 409 rules apply. |

The verdict is derived on the server. A red-then-green report that does not carry `script_sha256`, a current `template_version` and a `changed_test_paths` list is recorded as `unverified_template`. A reported hash that differs from the recompiled one is `repro_mismatch`, and any changed test path is `tests_modified`. The evidence grade of a verification posted this way is `asserted`, because StepStitch did not observe the run.

Response of `POST /session/{trace_id}/verify` for a bare report:

```json
{
  "status": "ok",
  "trace_id": "11111111-1111-4111-8111-111111111111",
  "verdict": "unverified_template",
  "pre_passed": false,
  "post_passed": true,
  "fix_ref": "fix-123",
  "base_commit": null,
  "fixed_commit": null,
  "evidence_grade": "asserted",
  "evidence_detail": "a caller reported this outcome; StepStitch did not observe it",
  "referee": {
    "outcome_verdict": "confirmed_fixed",
    "expected_script_sha256": "6128037f4c71ae55ac82694e44dd39db22a8b9eabf6d1635e1ef127aadb9f561",
    "script_sha256": null,
    "changed_test_paths": null,
    "template_version": null
  }
}
```

## Links

A link points from a failure to the ticket, pull request or CI run that answers it. The host stores the address as text and never opens it. Only `http` and `https` addresses with a host are kept.

| Route | Credential | Agent scopes | What it does |
| --- | --- | --- | --- |
| `GET /session/{trace_id}/links` | admin | repros, drafts | Links on a report, newest first. |
| `POST /session/{trace_id}/links` | admin | verify | Add a link. Body: `label` (1 to 120 characters), `url` (up to 2000), `kind` (`pull_request`, `ticket`, `ci_run` or `other`, default `other`), `status` (`open`, `claimed_fixed` or `closed`, default `open`). |
| `PUT /links/{link_id}` | admin | verify | Change `label`, `url` or `status`. At least one is required, and `kind` cannot change. |

A `verify` agent can write a link only on a trace where it posted a verification itself. An unknown trace and a trace it did not verify both answer 403, so it cannot tell them apart. A bad body is a 422.

Response of `POST /session/{trace_id}/links`:

```json
{
  "link": {
    "id": "22222222-2222-4222-8222-222222222222",
    "trace_id": "11111111-1111-4111-8111-111111111111",
    "kind": "pull_request",
    "label": "Fix pay button",
    "url": "https://git.example.test/pr/12",
    "status": "claimed_fixed",
    "created_by": "admin",
    "created_at": "2026-12-03T09:02:00+00:00",
    "updated_at": "2026-12-03T09:02:00+00:00"
  }
}
```

## Status

One report's status, safe to show to the person who filed it. It has three keys and no report text.

- `fixed`: the report's failure has a verification with the verdict `confirmed_fixed`. This is judged per failure, as on the failure board: when one bug is reported twice and the fix is proven on the older report, both reports read `fixed`. A report that arrives after its failure was proven also reads `fixed`. A proof still counts after retention has deleted the report it was made on.
- `in_progress`: not `fixed`, and a reproduction of this report failed as reported (only StepStitch Local measures that), or this report has a link or a verification.
- `received`: anything else.

`updated_at` is the newest time among the report, its own reproduction, verifications and links, and its failure's first proof.

| Route | Credential | Agent scopes | What it does |
| --- | --- | --- | --- |
| `GET /session/{trace_id}/status` | admin or ingest | none | The status of one report. |

An operator can read any report. The ingest credential reads a report whose submitting identity matches it. In both hosts StepStitch ships, the shared-token host and the OIDC host, every report is stored under one ingest identity, so the ingest token can read the status of any trace id it can name. There is no per-reporter protection unless the host that embeds the router supplies a `get_user_id` that returns a real identity. A report that does not exist and a report the caller may not read both answer 404. Without a credential the answer is 401.

```json
{
  "trace_id": "11111111-1111-4111-8111-111111111111",
  "status": "in_progress",
  "updated_at": "2026-12-03T09:02:00+00:00"
}
```

## Events

A feed of what changed, for a tool that polls. Nothing is pushed. Events are read from rows that already exist, so there is no events table to migrate or purge. An event names the trace and the app and says what happened. It never carries report text, link labels or link addresses.

| Route | Credential | Agent scopes | What it does |
| --- | --- | --- | --- |
| `GET /events` | admin | repros, drafts | Events, oldest first. Query: `after` (the `next` of the last page, up to 512 characters), `limit` (1 to 200, default 50). A cursor not in the feed's form is a 400. |

Pass the `next` of one page as `after` on the next call. `next` is null when the page is empty, so keep the cursor you already have.

An event appears in the feed about 5 seconds after its change is written, not at once. A request takes its time stamp before its write is saved, and two requests can be saved in the other order. The wait means a change saved late still sorts after your cursor, so the feed never skips one. Poll no faster than every few seconds.

The feed is read from stored rows. When retention purges a report, or an erase deletes it, its events leave the feed: its `report.received`, and the events of its links and verifications.

The feed emits these event types. The stage is the column the failure board uses.

| Type | Stage | When it is emitted |
| --- | --- | --- |
| `report.received` | untriaged | A report was stored. |
| `test.failed_as_reported` | reproduced | StepStitch Local only. A frozen reproduction was recorded with a red run that reproduced the failure. A deployed host has no frozen reproductions, so it never emits this. |
| `fix.claimed` | reproduced | A link was saved with the status `claimed_fixed`. Not yet proved. |
| `fix.verified` | fixed | A verification with the verdict `confirmed_fixed` was recorded. |
| `fix.failed_proof` | fix_failed | A verification with the verdict `held_out_failed`, `tests_modified` or `not_fixed` was recorded. |
| `link.updated` | none | A link was added or changed. |

Every event has `id`, `type`, `at`, `trace_id`, `app_id` and `stage`. A link event adds `link_id` and `status`. The `id` is the type and the row id. For a link, the row id is the link id, so every change to the same link repeats the same `id` with a new `at`. A consumer that drops duplicates should key on `id` plus `at`, or just follow the cursor. The feed shows each row as it is now, not a history: a link that was `claimed_fixed` and was then closed no longer produces `fix.claimed`. A link saved as `claimed_fixed` produces both `fix.claimed` and `link.updated`, with the same `at`, unless the report's failure already had a confirmed verification at or before that time, on this report or on any other report of the same failure. Then it produces `link.updated` only, because the fix is proven, not claimed. A proof saved after the link does not take back a `fix.claimed` already in the feed; it appears as its own `fix.verified`.

There is no `test.written` event. A test is compiled from the stored report each time it is requested, and no test is stored when that happens (the request is written to the audit trail, which is not an event source), so the store does not record when a test was written. The feed is read from reports, frozen reproductions, verifications and links, and none of those marks the moment of writing. The nearest event is `test.failed_as_reported`, which marks the first measured failure of a frozen reproduction.

```json
{
  "events": [
    {
      "id": "report.received:11111111-1111-4111-8111-111111111111",
      "type": "report.received",
      "at": "2026-12-03T09:00:00+00:00",
      "trace_id": "11111111-1111-4111-8111-111111111111",
      "app_id": "checkout-web",
      "stage": "untriaged"
    },
    {
      "id": "fix.claimed:22222222-2222-4222-8222-222222222222",
      "type": "fix.claimed",
      "at": "2026-12-03T09:02:00+00:00",
      "trace_id": "11111111-1111-4111-8111-111111111111",
      "app_id": "checkout-web",
      "stage": "reproduced",
      "link_id": "22222222-2222-4222-8222-222222222222",
      "status": "claimed_fixed"
    },
    {
      "id": "link.updated:22222222-2222-4222-8222-222222222222",
      "type": "link.updated",
      "at": "2026-12-03T09:02:00+00:00",
      "trace_id": "11111111-1111-4111-8111-111111111111",
      "app_id": "checkout-web",
      "stage": null,
      "link_id": "22222222-2222-4222-8222-222222222222",
      "status": "claimed_fixed"
    }
  ],
  "next": "2026-12-03T09:02:00.000000Z~link.updated:22222222-2222-4222-8222-222222222222"
}
```

## Audit

The durable trail of who read or changed what. Reading it is itself recorded. It is for people: no agent scope reaches it. The detail of an entry holds ids, never report text.

| Route | Credential | Agent scopes | What it does |
| --- | --- | --- | --- |
| `GET /audit` | admin | none | Entries, newest first. Query: `action`, `trace_id`, `limit` (1 to 500, default 100), `before` (the `next` of the last page, up to 512 characters). A cursor not in the route's form is a 400. |

`next` is null on the last page. A `trace_id` filter is applied after the page is read, so a page can hold fewer entries than `limit`, or none, while `next` is still set. Keep following `next` to reach every matching entry.

```json
{
  "status": "ok",
  "entries": [
    {
      "id": "33333333-3333-4333-8333-333333333333",
      "action": "stepstitch.events_read",
      "actor": "admin",
      "detail": {"after": false, "count": 3},
      "created_at": "2026-12-03T09:02:00+00:00"
    }
  ],
  "next": "WyIyMDI2LTEyLTAzVDA5OjAyOjAwKzAwOjAwIiwiMzMzMzMzMzMtMzMzMy00MzMzLTgzMzMtMzMzMzMzMzMzMzMzIl0"
}
```

## Pagination

| Route | Order | How to continue |
| --- | --- | --- |
| `/sessions` | Newest first | No cursor. Narrow with `project_id` or raise `limit` up to 200. |
| `/shapes` | Grouped by shape | No cursor. `limit` bounds how many recent reports are clustered. |
| `/corpus` | Newest first | No cursor. `limit` up to 500. |
| `/events` | Oldest first | Send the last `next` as `after`. |
| `/audit` | Newest first | Send the last `next` as `before`. |

Cursors are opaque strings. Do not build or parse them.

## Maintenance

Both routes remove data. Each is audited.

| Route | Credential | Agent scopes | What it does |
| --- | --- | --- | --- |
| `DELETE /session/by-user/{target_user_id}` | destructive admin | none | Delete every report stored under one user id, with the diagnostics and links kept for them. Read the note below first. |
| `POST /maintenance/purge-expired` | destructive admin | none | Delete the reports whose retention window has passed: the whole stored report, its fingerprint included, with its diagnostics and links. The audit trail keeps its own clock. |

Both routes delete the links of the reports they delete, and any other link whose report is already gone. Verifications are kept, each with its own fingerprint, so a proven fix still counts for its failure. A failure whose reports are all deleted leaves `/shapes` and the events feed.

In the shipped host every report is stored under the same ingest identity, `ingest-client`, in both auth modes. So erasing a real person's user id deletes nothing and still answers 200, and erasing `ingest-client` deletes every report. The route is useful when the host embeds the router with its own `get_user_id` that returns a real identity per user.

Response of `DELETE /session/by-user/{target_user_id}`. It names the user id and gives no count:

```json
{
  "status": "ok",
  "deleted_user_id": "example-user-id"
}
```

Response of `POST /maintenance/purge-expired`:

```json
{
  "status": "ok",
  "deleted": 0
}
```

## Host routes outside the v1 router

These are mounted by the host itself, not by `create_stepstitch_router`, so they are not in `docs/api/openapi.json`. They are written by hand. Paths are not under `/api/stepstitch/v1`. Agent tokens are never accepted on them, and every `/admin` route needs the admin credential.

| Route | Credential | Agent scopes | What it does |
| --- | --- | --- | --- |
| `GET /healthz` | none | none | Liveness. Returns `status` and the `revision` that is serving. |
| `GET /metrics` | none | none | Request metrics as plain text. |
| `GET /dashboard` | none | none | The operator console page. It asks for the admin token in the browser. |
| `GET /admin/status` | admin | none | Counts and the active privacy posture. |
| `GET /admin/posture` | admin | none | The facts shown on the Security page. A key the host cannot back is left out. |
| `GET /admin/setup` | admin | none | The Setup page steps, each checked live. |
| `GET /admin/setup/ci-workflow` | admin | none | The CI workflow file as a download. |
| `GET /admin/blockers` | admin | none | Setup blockers in plain words. |
| `GET /admin/guide` | admin | none | The console guide state. It is unavailable outside the demo. |
| `GET /admin/config/scrub` | admin | none | The scrub overrides on top of the base profile. |
| `PUT /admin/config/scrub` | admin | none | Save scrub overrides. They can only tighten the base profile. |
| `GET /admin/config/repro` | admin | none | The stored reproduction settings and their readiness. |
| `PUT /admin/config/repro` | admin | none | Save reproduction settings. Body: `{"config": {...}}`. A value that looks like a credential is refused. |
| `GET /admin/config/apps` | admin | none | App names and owners, and the app ids seen in reports. |
| `PUT /admin/config/apps` | admin | none | Replace the app names. Body: `{"apps": {"<app id>": {"name": "...", "owner": "..."}}}`. A name is up to 80 characters and `owner` is optional. At most 200 apps. |
| `POST /admin/scrub/preview` | admin | none | Show what the scrub does to a piece of text. |
| `GET /admin/session/{trace_id}/execution` | admin | none | How far the reproduction of one report got, and what is blocking it. |
| `POST /admin/agents` | admin | none | Register an agent. Body: `name`, `scope`. The token is returned once and stored only as a hash. A name already held by an active agent is a 409. |
| `GET /admin/agents` | admin | none | Registered agents and when each was last used. Each token's `last_used` is stored on its own row when it makes an allowed request, at most once a minute, so it is right to within a minute whatever other tokens do. Null means the token has made no allowed request since the host was upgraded to this release, or never. |
| `POST /admin/agents/{agent_id}/revoke` | admin | none | Revoke an agent token. |

Response of `GET /admin/config/apps` on a host with no names saved:

```json
{
  "status": "ok",
  "apps": {},
  "seen": ["checkout-web"]
}
```

Response of `GET /admin/posture`. The keys depend on what the host can back:

```json
{
  "profile": "financial-services-enterprise",
  "retention_days": 30,
  "last_report_at": "2026-12-03T09:00:00+00:00",
  "scrub_refusals_7d": 0,
  "service_version": "0.15.0",
  "distinct_users": 1
}
```

### Local only

These exist only when the host runs in local mode, on the developer's own machine. A deployed host does not mount them. They run a browser test, so they take time and reach the network.

| Route | Credential | Agent scopes | What it does |
| --- | --- | --- | --- |
| `POST /admin/session/{trace_id}/reproduce` | admin | none | Run the reproduction of one report. Body: `runs`, `timeout_seconds`. |
| `POST /admin/session/{trace_id}/freeze` | admin | none | Record the exact reproduction that will judge a fix, and measure the red run. |
| `POST /admin/session/{trace_id}/verify-fix` | admin | none | Run the frozen reproduction again after a change and record what was observed. |

### Demo only

These are mounted only under `stepstitch start --demo`, the guided local demo, on StepStitch Local. A normal host does not have them, and neither does the hosted read-only sample.

| Route | Credential | Agent scopes | What it does |
| --- | --- | --- | --- |
| `GET /admin/demo/runner` | admin | none | The state of the demo's browser runner. |
| `POST /admin/demo/runner/install` | admin | none | Install the runner. This is the one network fetch the demo makes. |
| `POST /admin/demo/apply-fix` | admin | none | Apply the fix to the demo repository. |
| `POST /admin/demo/reset` | admin | none | Put the demo repository back to the start. |

### The read-only sample at `/demo`

A Postgres host started with `STEPSTITCH_DEMO_MODE=1` also mounts the read-only sample console under `/demo`: its own copy of the console and of the read routes above (for example `/demo/dashboard`, `/demo/healthz` and `/demo/api/stepstitch/v1/...`), served from a synthetic dataset held in memory. It needs no credential and accepts none. Anything other than `GET`, apart from the export previews, is refused with 403. It cannot read or change the host's own store. The same app runs on its own with `uvicorn server.demo_app:app`. Leave the variable unset on a private deployment.
