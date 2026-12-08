# Headless console example

A small page and one script that show the open failures of a StepStitch host and refresh when something changes. It uses only the public HTTP API. Copy the folder and change it to start your own console.

It has no build step, no framework, no CDN, no external font and no external script. Three files: `index.html`, `console.js` and this README.

## What it shows

- The open failures: the stage, the app, how many reports, and the newest link (a pull request, ticket or CI run).
- A short list of what changed, from the events feed.
- A line saying when it last polled.

It polls. Nothing is pushed. Every few seconds it asks the feed for events after the last cursor it holds. If any came back, it reads the queue again.

When you first connect, the page reads the feed from its start, 200 events at a time, a few pages per tick so the page stays responsive. While it is not at the end of the feed it says "Catching up: N events read so far". With a token that cannot read `/shapes` the queue is built from those events, so it is partial until the feed is read to its end. The page hides it and says so, and does not show it as current. If a burst of events leaves the page behind again, it says the same.

If the host answers 401 or 403 while polling, the page stops, says the host refused the token, and does not try again. After a network failure it waits longer between tries (up to five minutes) and says so, and it goes back to the normal interval when the host answers.

## What it calls

All routes sit under `/api/stepstitch/v1`. All are `GET`. The script writes nothing.

| Route | Used for |
| --- | --- |
| `GET /shapes` | The queue: failures grouped by shape, with their stage, apps and newest link. |
| `GET /events?after=<cursor>&limit=<n>` | The poll. The `next` of one page is the `after` of the next. |
| `GET /session/{trace_id}/links` | The newest link of a report, when `/shapes` is not available to the token. |

The routes are documented in `docs/api-reference.md` and listed in `docs/api/openapi.json`. A test reads `console.js` and fails if any request goes to a route that file does not have. It also runs the script against a fake host and checks every request it makes.

## Which credential to use

Use the least privileged one that does what you need.

- An agent token with the `repros` scope reads `/events` and `/session/{trace_id}/links`. That is the lowest scope that can. A `summaries` agent is refused on both routes. `drafts` also works but is wider than needed. The agent scope table is in `service/stepstitch_service/host/agents.py`.
- No agent scope can read `/shapes`. It answers 403 to an agent token. Only the admin token reads it.

So the script tries `/shapes` first. If the token is an admin token, the queue is built from the shapes. If the host answers 403, the script falls back to the feed. It then shows one row per report instead of one row per failure, with the stage and app from the events and a link from `/session/{trace_id}/links`. The heading, the column names and the line under the heading change to say this is one row per report. The link is the newest created one, which is not always the one changed last. The page looks up the links of the 25 newest open reports on each refresh. Older rows say "Link not looked up".

In this mode a report counts as fixed once a `fix.verified` event has arrived for it. Later `fix.claimed` or `link.updated` events do not reopen it. Only a `fix.failed_proof` event does.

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

The address and the token stay in the page's memory. The token field is not inside a form, so a browser has no form to offer to save, but check this in your own browser. The script never writes them to storage or to a cookie, and never puts them in a URL. The token travels only in the `Authorization` header of a request to the address you typed. Disconnect clears the token field. Reload the page and you type them again.

## Cross-origin: read this before you open the file

The host does not send CORS headers. Nothing in the host code configures them, and there is no setting to turn them on. A browser therefore refuses to hand the answers to a page from another origin. That covers a page opened from disk (`file://`), and a page served on a different port from the host.

The honest way to run the example is to put the page and the API behind one origin, using a proxy you control. This Caddy file is an example to adapt. It has not been run here, and its directives were checked only against the Caddy v2 documentation (the `bind`, `root` and automatic HTTPS pages):

```
http://127.0.0.1:8080 {
	bind 127.0.0.1
	handle /api/* {
		reverse_proxy 127.0.0.1:8321
	}
	handle {
		root * examples/headless-console
		file_server
	}
}
```

- `bind 127.0.0.1` keeps the proxy on this machine. Without it Caddy listens on every interface, and the host's whole `/api/*` surface, which accepts the admin token, would be open to your network.
- The `http://` in the site address keeps Caddy from turning on its own HTTPS for this loopback address.
- A relative `root` is resolved from the directory Caddy starts in. Run Caddy from the root of this repository, or replace the path with the full path of `examples/headless-console` on your machine.

Then open `http://127.0.0.1:8080/` and use `http://127.0.0.1:8080` as the host address. Any reverse proxy that does the same split works. The page fills in its own origin as the default host address.

The page carries a Content-Security-Policy with `connect-src 'self'`, so it can only call the origin it was served from. That is the same rule the missing CORS headers force, so it costs nothing here. If you add CORS headers in your own proxy and want a different host, add that host to `connect-src` in `index.html`. A host behind a path prefix works: type the address with the prefix, such as `https://proxy.example.test/stepstitch`.

Use `https://` for any address that is not on this machine. The page warns when you type plain `http://` for another machine, because the token would travel in clear.

If the browser cannot reach the host, the page says so and points here. It mentions CORS only as one thing to check, and only when it has never reached the host in this session.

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
