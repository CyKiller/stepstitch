import { RELEASE_TAG } from "./version";

// Canonical site origin. Defaults to the live Vercel host; set
// NEXT_PUBLIC_SITE_URL to the custom domain once it is wired up.
export const SITE_URL =
  process.env.NEXT_PUBLIC_SITE_URL ?? "https://stepstitch.vercel.app";

export const GITHUB_URL = "https://github.com/CyKiller/stepstitch";
export const NPM_URL = "https://www.npmjs.com/package/@stepstitch/tracker";
export const DOCS_URL = `${GITHUB_URL}#readme`;
// Release links are derived, never written out by hand: see lib/version.ts.
export const RELEASES_URL = `${GITHUB_URL}/releases`;
export const LATEST_RELEASE_URL = `${RELEASES_URL}/tag/${RELEASE_TAG}`;

// Bring your own UI: the guide, the API reference, the OpenAPI file and a working example.
// These paths ship with 0.15.0.
export const BYO_CONSOLE_URL = `${GITHUB_URL}/blob/main/docs/build-your-own-console.md`;
export const API_REFERENCE_URL = `${GITHUB_URL}/blob/main/docs/api-reference.md`;
export const OPENAPI_URL = `${GITHUB_URL}/blob/main/docs/api/openapi.json`;
export const HEADLESS_EXAMPLE_URL = `${GITHUB_URL}/tree/main/examples/headless-console`;
