# Build your own console

The console that ships with a StepStitch host is one front end over a public HTTP API. You can build another one for your own team: a wall display, a page in your portal, a bot that posts to chat. This page is the path. It does not repeat the API, and it points to the two things that do.

- [API reference](api-reference.md) lists every route, its credential, its agent scopes and its errors. `docs/api/openapi.json` is the same list for a code generator.
- [examples/headless-console](../examples/headless-console/README.md) is a working page and one script, with no build step. Copy the folder and change it.

## The path

1. Read the [API reference](api-reference.md), the sections on credentials, Failures, Links, Events and Pagination.
2. Run the example against a demo host: `npx stepstitch start --demo --no-browser`, then follow the example's README.
3. Copy the folder. Replace what it shows with what your team needs.
4. Pick the smallest credential that works (next section) and put your page behind the same origin as the host (the section after that).

## Which credential for what

A host has two bearer tokens, the ingest token and the admin token, and it can issue named agent tokens (they start with `ssa_`). Each agent token has one scope. The scope table is in `service/stepstitch_service/host/agents.py`, and the API reference states the result for every route.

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
- **Reporter status.** `GET /session/{trace_id}/status` answers `received`, `in_progress` or `fixed`, safe to show to the person who filed the report. In both hosts StepStitch ships, every report is stored under one ingest identity, so the ingest token can read the status of any trace id it can name. Do not treat the status route as private per reporter.
- **The events feed.** `GET /events`, described next.

## Poll the events feed with the cursor

Nothing is pushed. You ask for events after a cursor and you get the next page, oldest first. Each response has `events` and `next`. Send the `next` of one page as `after` on the next call. Cursors are opaque: do not build or parse them. A cursor the feed did not issue is a 400.

`next` is null when a page is empty, so keep the cursor you already have. To start from the beginning, send no `after`. The first read of a long-lived host is therefore a catch-up: keep reading until a page comes back short or empty.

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

setInterval(poll, 5000)
```

Things the feed does and does not say:

- An event has `id`, `type`, `at`, `trace_id`, `app_id` and `stage`. A link event adds `link_id` and `status`. It never carries report text, link labels or link addresses. To show a label, read the link.
- The feed shows each row as it is now, not a history. A link that was `claimed_fixed` and was then closed no longer produces `fix.claimed`.
- The `id` of a link event repeats for every change to the same link, with a new `at`. Follow the cursor, or drop duplicates on `id` plus `at`.
- Each read of the feed is written to the audit log, so a poll every five seconds is a lot of audit entries. Poll as slowly as your team can bear.
- `test.written` is not an event. A test is compiled from the stored report each time someone asks for it, and nothing is stored when that happens, so there is no moment to report. The nearest event is `test.failed_as_reported`, and only StepStitch Local emits it.
- A `fix.claimed` event means someone said it is fixed. Only `fix.verified` means a measured run proved it.

## Serve it from the same origin

The host sends no CORS headers, and nothing in its code can turn them on. A browser refuses to hand the answers to a page from another origin, including a page opened from disk and a page on another port. Serve your page and the API from one origin, or put a proxy in front of both. The example's README has a Caddy file for that, and it explains why the proxy should bind to loopback only.

If you build a server-side tool instead of a page, CORS does not apply and you can call the host directly.

## Show what the data can back

- A null `last_used` on a token means "not seen in the newest accesses". It does not mean "never used". The host reads the newest 200 accesses, so a token last used long ago can read null. Say "not seen recently".
- Retention removes old reports, so the leadership figures in `overview.leadership` of `/shapes` reach back only as far as the stored reports. The block says where they start (`covered_since` and `window_start`). Show that date, as the console does.

## Next

- Operate the host you are reading from: [Operate and secure a host](operate.md).
- The whole set of guides: [docs index](README.md).
