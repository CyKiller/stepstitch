# Web app reference integration

How a web app mounts the StepStitch SDK. The wiring is intentionally tiny: one React
component on the front end and the StepStitch router on the back end. For a new app,
`npx stepstitch init` writes the same wiring for you (see
[Getting started](../../docs/getting-started.md#the-guided-path)).

## Activation (2 steps)

### 1. Add the dependencies

**Frontend (your app's `package.json`):**
```jsonc
"dependencies": {
  "@stepstitch/tracker": "^0.15.0"
}
```

Or run `npm install @stepstitch/tracker`. The SDK is published on npm.

**Backend (your Python requirements):**
```
stepstitch-service>=0.15,<0.16
```
Mount the router from `stepstitch_service` in your FastAPI app under `/api`, injecting
your own auth and database callables (see
[Mount the service in your host app](../../docs/DEPLOY.md#1-mount-the-service-in-your-host-app)),
so `/api/stepstitch/v1/*` goes live. If you would rather not mount it yourself, run the
ready-made host in [`server/`](../../server/) and add a same-origin route in your app that
forwards reports to it with the ingest token attached (the main
[README](../../README.md) shows that proxy); point the reporter's `ingestEndpoint` at that route.

### 2. Mount the reporter

Copy `report-bug.tsx` into your app (e.g. `components/stepstitch/report-bug.tsx`) and
render it once near the root, wired to your app's existing consent state:

```tsx
// in app/layout.tsx (or a client shell)
<StepStitchReporter hasConsent={analyticsConsentGranted} />
```

If your app already initializes an analytics/consent gate, reuse that same consent gate so StepStitch never
captures before the user has opted in (and honors GPC/DNT automatically).

## Add the dependency before the component

`import { StepStitchTracker } from "@stepstitch/tracker"` is a bare specifier. Bundlers
resolve it at build time (static *and* dynamic forms), so a missing package fails the
build. Install the dependency before you copy `report-bug.tsx` into your app.

## Verification once activated

- `npm run type-check` and `npm run build` (route + bundle).
- End-to-end: grant consent → click/error → "Report a problem" → confirm the report
  appears in the StepStitch console → copy the generated test → run it locally with
  Playwright.
