# Build your own console

The console that ships with a StepStitch host is one front end over a public HTTP API. You can build another one for your own team: a wall display, a page in your portal, a bot that posts to chat. This page is the path. It does not repeat the API, and it points to the two things that do.

- [API reference](api-reference.md) lists every route, its credential, its agent scopes and its errors. `docs/api/openapi.json` is the same list for a code generator.
- [examples/headless-console](../examples/headless-console/README.md) is a working page and one script, with no build step. Copy the folder and change it.

## The path

1. Read the [API reference](api-reference.md), the sections on credentials, Failures, Links, Events and Pagination.
2. Run the example against a demo host: `npx stepstitch start --demo --no-browser` (0.15.0 or later; StepStitch Local serves on port 8321), then follow the example's README.
3. Copy the folder. Replace what it shows with what your team needs.
4. Pick the smallest credential that works (next section) and put your page behind the same origin as the host (the section after that).

## Which credential for what

What each token is and where it comes from is in [Operate and secure a host](operate.md#tokens). This table is only about a console. The scope table is in `service/stepstitch_service/host/agents.py`, and the API reference states the result for every route.

| You want to | Use | Why |
| --- | --- | --- |
| Poll the events feed | An agent token with the `repros` scope | It is the lowest scope that can read `/events`. A `summaries` token is refused. |
| Read the links on a report | `repros` | Same scope, `GET /session/{trace_id}/links`. |
| Read the failure queue (`/shapes`) | The admin token | No agent scope reaches `/shapes`. It answers 403 to an agent token. |
| Write a link from CI | An agent token with the `verify` scope | It can write a link only on a trace it posted a verification for. |
| Show a reporter the status of their report | The ingest token | `GET /session/{trace_id}/status` returns three keys and no report text. |
| Read the audit log | The admin token | No agent scope reaches it. |

Do not put the admin token in a page that other people open. If your console only needs the feed, give it a `repros` token. To make one, call `POST /admin/agents` with the admin token and a body of `{"name": "my-console", "scope": "repros"}`. The token is in the answer once and the host stores only a hash, so copy it then. Revoke it from the Security page of the console or with `POST /admin/agents/{agent_id}/revoke`.

Everything an agent token reads passes the host's outbound guard. The guard can redact a value and adds `_egress` and `_provenance` to most bodies. Ignore keys you do not know.

## The pieces

- **The queue.** `GET /shapes` groups reports into failures. Each failure has a stage, the apps it was seen in, a count and its newest link. Use `?app=<app id>` to narrow to one app. There is no cursor, and `limit` bounds how many recent reports are clustered.
- **Links.** A link ties a failure to a ticket, pull request or CI run. Read them with `GET /session/{trace_id}/links`. The host stores the address as text and never opens it.
- **Reporter status.** `GET /session/{trace_id}/status` answers `received`, `in_progress` or `fixed`, safe to show to the person who filed the report. `fixed` is judged per failure, as on the queue: a report reads `fixed` when any report of the same failure has a proven fix. In both hosts StepStitch ships, every report is stored under one ingest identity, so the ingest token can read the status of any trace id it can name. Do not treat the status route as private per reporter.
- **The events feed.** `GET /events`, described next.

## Poll the events feed with the cursor

Nothing is pushed. You ask for events after a cursor and you get the next page, oldest first. Each response has `events` and `next`. Send the `next` of one page as `after` on the next call. Cursors are opaque: do not build or parse them. A cursor not in the feed's form is a 400.

`next` is null when a page is empty, so keep the cursor you already have. To start from the beginning, send no `after`. The first read of a long-lived host is therefore a catch-up: keep reading until a page comes back short or empty.

An event reaches the feed about 5 seconds after its change is written. The host waits so that a change saved a moment late still lands after your cursor and is never skipped. Polling faster than that only finds nothing new.

Port 8080 below is the optional same-origin proxy from the example's README, which serves the page and forwards `/api/*` to the host. StepStitch Local itself runs on 8321; a server-side tool can call `http://127.0.0.1:8321/api/stepstitch/v1` directly.

```js
// Node 20+, or a browser page served from the same origin as the host.
// Values are made up.
const base = "http://127.0.0.1:8080/api/stepstitch/v1"
const token = "ssa_example-token"
let cursor = null

async function poll() {
  for (;;) {
    const url = new URL(base + "/events")
    url.searchParams.set("limit", "200")
    if (cursor) url.searchParams.set("after", cursor)
    const res = await fetch(url, { headers: { Authorization: "Bearer " + token } })
    if (res.status === 401 || res.status === 403) throw new Error("the host refused the token")
    if (!res.ok) return                       // try again on the next tick
    const page = await res.json()
    for (const event of page.events) handle(event)
    if (page.next) cursor = page.next         // null on an empty page: keep the old one
    if (page.events.length < 200) return      // caught up
  }
}

// One poll at a time: the next starts 5 seconds after the last one ends, so a slow
// catch-up never overlaps the next tick and no event is handled twice.
async function loop() {
  try { await poll() } catch (err) { console.error(err); return }
  setTimeout(loop, 5000)
}
loop()
```

Things the feed does and does not say:

- An event has `id`, `type`, `at`, `trace_id`, `app_id` and `stage`. A link event adds `link_id` and `status`. It never carries report text, link labels or link addresses. To show a label, read the link.
- The feed shows each row as it is now, not a history. A link that was `claimed_fixed` and was then closed no longer produces `fix.claimed`.
- When retention purges a report, or an erase deletes it, its events leave the feed, with the events of its links and verifications.
- The `id` of a link event repeats for every change to the same link, with a new `at`. Follow the cursor, or drop duplicates on `id` plus `at`.
- Each read of the feed is written to the audit log, so a poll every five seconds is a lot of audit entries. Poll as slowly as your team can bear.
- `test.written` is not an event. A test is compiled from the stored report each time someone asks for it, and nothing is stored when that happens, so there is no moment to report. The nearest event is `test.failed_as_reported`, and only StepStitch Local emits it.
- A `fix.claimed` event means someone said it is fixed, and the failure had no proof yet at that moment, on any of its reports. Only `fix.verified` means a measured run proved it.

## Serve it from the same origin

The host sends no CORS headers, and nothing in its code can turn them on. A browser refuses to hand the answers to a page from another origin, including a page opened from disk and a page on another port. Serve your page and the API from one origin, or put a proxy in front of both. The example's README has a Caddy file for that, and it explains why the proxy should bind to loopback only.

If you build a server-side tool instead of a page, CORS does not apply and you can call the host directly.

## Show what the data can back

- Each token's `last_used` is stored on its own row and is right to within a minute, however busy other tokens are. A null `last_used` means the token has made no allowed request since the host was upgraded to this release, or never. It does not prove the token was never used before the upgrade, so do not say "never used".
- Retention removes old reports, so the leadership figures in `overview.leadership` of `/shapes` reach back only as far as the stored reports. The block says where they start (`covered_since` and `window_start`). Show that date, as the console does.

## Next

- Operate the host you are reading from: [Operate and secure a host](operate.md).
- The whole set of guides: [docs index](README.md).
