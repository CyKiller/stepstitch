/**
 * The console's role pages, as 0.15.0 ships them (`host/dashboard.py`: ROLE_LABELS and
 * each rolePage title). The titles are the console's own headings, word for word; the
 * summaries say only what each page shows. A role is a front page, not an access level:
 * the console says so itself, and nothing here claims otherwise.
 */
export const ROLE_PAGES = [
  {
    role: "Support",
    title: "Where is this customer's report?",
    summary:
      "Look a report up and see where it stands. No tests, no code, and nothing the customer typed.",
  },
  {
    role: "Security",
    title: "What StepStitch holds, and who can reach it",
    summary:
      "Read from the running host: what it stores, the tokens that can reach it, data requests, and an audit log of every read and change of evidence.",
  },
  {
    role: "Leadership",
    title: "Are customer bugs getting fixed, and can we prove it?",
    summary:
      "Fixes proven, the median time from report to proven fix, and reports that came back after one, by week and by app.",
  },
] as const;

/**
 * The routes a team's own UI starts from, relative to the API base path
 * (/api/stepstitch/v1). Each is in docs/api-reference.md.
 */
export const BYO_ROUTES = [
  { route: "GET /events?after=<cursor>", what: "Events feed" },
  { route: "GET /session/{trace_id}/status", what: "Reporter status" },
  { route: "GET /session/{trace_id}/links", what: "Links to tickets and PRs" },
  { route: "GET /audit", what: "Audit log" },
] as const;
