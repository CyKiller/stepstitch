/**
 * The numbers the home page's proof strip shows, each with where it comes from.
 *
 * Nothing here is typed from memory. `web/tests/home.test.ts` reads the benchmark document
 * and the runner and fails if any figure below stops matching its source, so the strip
 * cannot drift from what the repository measured.
 */

/** How many runs the referee makes, and how many must fail, before a test counts. */
export const REFEREE_RUNS = 5;

/** Where the referee count is defined, and the tests that pin it (dead app included). */
export const REFEREE_SOURCE = {
  path: "service/stepstitch_service/runner.py",
  tests: ["service/tests/test_referee.py", "service/tests/test_runner.py"],
};

/** docs/benchmark-sdk-overhead.md, the result table, as published. */
export const BENCHMARK = {
  doc: "docs/benchmark-sdk-overhead.md",
  date: "2026-11-29",
  runs: 5,
  stepstitchVersion: "0.13.0",
  rrwebVersion: "2.2.2",
  scriptTime: { stepstitch: "+4 ms", rrweb: "+314 ms" },
  capture: { stepstitch: "6.5 KB", rrweb: "2.6 MB" },
} as const;

/** The offline proof check, and the sample proof anyone can run it against. */
export const PROOF_SOURCE = {
  path: "service/stepstitch_service/fixproof.py",
  sample: "web/public/fixproof.json",
};
