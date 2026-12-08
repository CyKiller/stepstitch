# Headless console example

A small page and one script that show the open failures of a StepStitch host and refresh when something changes. It uses only the public HTTP API. Copy the folder and change it to start your own console.

It has no build step, no framework, no CDN, no external font and no external script. Three files: `index.html`, `console.js` and this README.

## What it shows

- The open failures: the stage, the app, how many reports, and the newest link (a pull request, ticket or CI run).
- A short list of what changed, from the events feed.
- A line saying when it last polled.

It polls. Nothing is pushed. Every few seconds it asks the feed for events after the last cursor it holds. If any came back, it reads the queue again.

## What it calls

All routes sit under `/api/stepstitch/v1`. All are `GET`. The script writes nothing.

| Route | Used for |
| --- | --- |
| `GET /shapes` | The queue: failures grouped by shape, with their stage, apps and newest link. |
| `GET /events?after=<cursor>&limit=<n>` | The poll. The `next` of one page is the `after` of the next. |
| `GET /session/{trace_id}/links` | The newest link of a report, when `/shapes` is not available to the token. |

The routes are documented in `docs/api-reference.md` and listed in `docs/api/openapi.json`. A test reads `console.js` and fails if it names a route that file does not have.

## Which credential to use

Use the least privileged one that does what you need.

- An agent token with the `repros` scope reads `/events` and `/session/{trace_id}/links`. That is the lowest scope that can. A `summaries` agent is refused on both routes. `drafts` also works but is wider than needed. The agent scope table is in `service/stepstitch_service/host/agents.py`.
- No agent scope can read `/shapes`. It answers 403 to an agent token. Only the admin token reads it.

So the script tries `/shapes` first. If the token is an admin token, the queue is built from the shapes. If the host answers 403, the script falls back to the feed. It then shows one row per report instead of one row per failure, with the stage and app from the events and the newest link from `/session/{trace_id}/links`. It looks up the links of the 25 newest open reports on each refresh.

The feed never carries report text, link labels or link addresses, so the fallback rows say "Report", a short trace id and the last event type.

To make a `repros` agent token with the admin token:

```
curl -X POST http://127.0.0.1:8321/admin/agents \
  -H "Authorization: Bearer <admin token>" \
  -H "Content-Type: application/json" \
  -d '{"name": "example-console", "scope": "repros"}'
```

The token is in the answer, once. Everything an agent reads passes the host's outbound guard, so a link label or address that holds personal data can come back redacted.

## Run it against a local host

1. Start a host with the demo data:

   ```
   npx stepstitch start --demo --no-browser
   ```

   It prints a dashboard address like `http://127.0.0.1:8321/dashboard#ss=<token>`. The part after `ss=` is the admin token.

2. Serve this folder from the same origin as the host. See the next section for why.

3. Open the page, type the host address and a token, and press Connect.

The address and the token stay in the page's memory. The script never writes them to storage or to a cookie, and never puts them in a URL. The token travels only in the `Authorization` header of a request to the address you typed. Disconnect clears the token field. Reload the page and you type them again.

## Cross-origin: read this before you open the file

The host does not send CORS headers. Nothing in the host code configures them, and there is no setting to turn them on. A browser therefore refuses to hand the answers to a page from another origin. That covers a page opened from disk (`file://`), and a page served on a different port from the host.

The honest way to run the example is to put the page and the API behind one origin, using a proxy you control. For example, with Caddy:

```
:8080 {
	handle /api/* {
		reverse_proxy 127.0.0.1:8321
	}
	handle {
		root * examples/headless-console
		file_server
	}
}
```

Then open `http://127.0.0.1:8080/` and use `http://127.0.0.1:8080` as the host address. Any reverse proxy that does the same split works. The page fills in its own origin as the default host address.

If the browser cannot reach the host, the page says so and points here.

## What it leaves out

- No writes. It does not add or change links, post verdicts or change settings.
- No push. There are no webhooks or streams. It polls.
- No login. It takes a token you paste. It does not do OIDC sign-in.
- No saved state. Nothing survives a reload, on purpose.
- No paging of the queue. `/shapes` has no cursor. It shows what one call returns.
- No `test.written` event. The feed does not emit it, so the page cannot show it. A test is compiled from the stored report each time it is requested, and the store does not record when. The nearest event is `test.failed_as_reported`.
- No charts, filters or role views. The dashboard has those. This is the part a team can replace.

## Safe by construction

Data from the host reaches the page as text or as DOM nodes made with `createElement`. The script never builds markup from a string. A link address becomes an anchor only if it parses as `http` or `https`. The anchor opens in a new tab with `rel="noopener noreferrer"`. Any other address is shown as plain text.

The example uses made-up values only. Replace the host address and token with your own.
