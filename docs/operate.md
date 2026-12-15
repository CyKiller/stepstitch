# Operate and secure a host

What to run, watch and lock down once a StepStitch host holds real reports. For the first deploy, start with [DEPLOY.md](DEPLOY.md). Every route named here is in the [API reference](api-reference.md).

The console's Security page shows most of these facts live, read from the running host. A fact the host cannot back is left out of the page, not shown as zero.

## Retention and purge

A report is kept for `RETENTION_DAYS` days (default 30). After that it is purged. The expiry date is stamped when the report arrives, so a new `RETENTION_DAYS` applies to new reports only.

A purge deletes the whole stored report: its body, its fingerprint, its diagnostics and its links. Verifications are kept, each with its own fingerprint, so a later report of a bug with a proven fix still matches that fix, and the fix still counts as proven. A failure whose reports are all purged leaves the queue and the events feed, whether or not it was fixed.

Purge is scheduled. It is never a console button.

- A loop in the host runs the purge on a timer. `RETENTION_PURGE_INTERVAL_SECONDS` sets it (default 3600, one hour). Set it to `0` to turn the loop off. The Security page says "Expired reports are purged on a schedule" when the interval is known.
- You can also run one pass by hand with `POST /maintenance/purge-expired`. It needs the admin token (with OIDC sign-in, an admin role). It answers with a `deleted` count.
- A failed pass is logged and the loop keeps going.

Purging a body does not touch the audit log. The audit log has its own table and the host has no code that deletes from it.

## Tokens

This is the one place the tokens are explained; other guides link here. A host has two
long-lived bearer tokens, and it can issue narrower agent tokens.

| Token | Who holds it | What it can do | Where it comes from |
|---|---|---|---|
| Ingest token (`STEPSTITCH_INGEST_TOKEN`) | your app's **server** route, never browser code | send reports (`POST /session`) and read a report's three-key status | Local: printed by `stepstitch start`. A host: you set it in the environment. |
| Admin token (`STEPSTITCH_ADMIN_TOKEN`) | the operator, in the console | read evidence, drafts and configuration; manage agent tokens | Local: the part of the dashboard address after `#ss=`. A host: you set it, or use OIDC sign-in instead. |
| Agent token, `summaries`, `repros` or `drafts` scope (starts with `ssa_`) | a coding agent, a custom console | read what its scope allows; it cannot record a verdict | the console, `POST /admin/agents`, or `stepstitch start --connect` |
| Agent token, `verify` scope | CI, as the `STEPSTITCH_VERIFY_TOKEN` secret | fetch a reproduction, post a measured result, read and download the FixProof statement, and add or change links on traces it verified; nothing else | the console (its Setup page offers one), or `POST /admin/agents` |

Set the two long-lived tokens in the environment, as described in [DEPLOY.md](DEPLOY.md).
With OIDC sign-in, people sign in instead of sharing the admin token, and the SDK still uses
the ingest token. Scoped agent tokens work the same way in both modes: the host checks each
`ssa_` token against its scope whether operators sign in with OIDC or share the admin token.

Do not give an agent or a CI job the admin token. Use the narrowest scope that works:
`repros` for a coding agent or a console, `verify` for CI. Which scope reaches which route is
in the [API reference](api-reference.md); see also [connect-an-agent.md](connect-an-agent.md)
and [Build your own console](build-your-own-console.md).

- A new agent token is shown once. The host stores only a hash.
- The Security page lists every token with its scope. To revoke one, press Revoke and then confirm. The API call is `POST /admin/agents/{agent_id}/revoke`. A revoked token is refused from then on.
- Each token's "last used" is stored on its own row whenever it makes an allowed request, at most once a minute, so it is right to within a minute however busy other tokens are. A null "last used" means the token has made no allowed request since the host was upgraded to this release, or never. Check before you revoke a token on that alone: a CI token may simply not have run since the upgrade.
- Two active tokens cannot share a name. CI's right to link a report is tied to its token's name.
- To replace the admin or ingest token, change the environment variable and restart the host. Update every SDK and CI job that held the old ingest token.

## The audit log

The host writes who read or changed what to a durable audit table. Reading the log is itself recorded. It holds action names, actors and ids, never report text. No agent scope can read it.

- `GET /audit` pages through it, newest first. Send the `next` of one page as `before`. See the API reference.
- The Security page has "Download the audit log". It reads page after page (500 entries each) and offers the result as one JSON file, with a copy button. If a page cannot be read, the page says the file is partial and lets you read on from where it stopped. One download reads at most 100 pages, the newest 50,000 entries, and says so when the log is longer. For older entries, page through `GET /audit` yourself.
- Every read of the events feed is an audit entry, so a console that polls often will add many.
- Under OIDC sign-in, each entry carries the real operator. With the shared admin token, the actor is the shared name.
- The audit table has no purge in the host code. Plan its size and its own retention in your database.

## Erase one user's reports

This is an admin API call. It is not a console button: the console never edits or deletes evidence. The route is `DELETE /session/by-user/{target_user_id}` and it needs the destructive admin credential (the admin token in the shared-token host, an admin role under OIDC). It deletes the user's reports with their diagnostics and links.

Read this before you use it. In the host StepStitch ships, every report is stored under one ingest identity, `ingest-client`, in both auth modes. So:

- erasing a real person's id deletes nothing and still answers 200;
- erasing `ingest-client` deletes every report.

The route is useful only on a host that embeds the router with its own `get_user_id` that returns a real identity for each user. The Security page shows a note about this when the host has more than one distinct user id. The Maintenance section of the [API reference](api-reference.md) has the details.

## Posture to check

- Run the host behind TLS. The tokens travel in a header.
- Keep the host's port off the open network. A proxy that serves a console page should expose only what it needs.
- Check the posture facts on the Security page: the profile, retention, the last report time, refusals in the last 7 days (shown only when the host keeps a durable audit log) and the version.
- Set `STEPSTITCH_PROFILE` to the strictest profile your data allows. See [DEPLOY.md](DEPLOY.md).
- The host has no CORS headers. Serve any custom console from the same origin.

## Backups

The host has no backup or restore code. A host keeps its data in the database you give it, so back that database up with your own tools, and test a restore. Remember that a restored backup brings back reports that a purge or an erase had removed.
