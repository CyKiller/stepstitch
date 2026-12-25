/**
 * The red→green loop, run against a real StepStitch host.
 *
 * This is what your CI does, condensed into one script so you can watch it happen:
 *
 *   1. make sure the bug is active
 *   2. fetch the generated reproduction for a trace
 *   3. run it            -> expected to FAIL   (red: the bug is real)
 *   4. apply the fix
 *   5. run it again      -> expected to PASS   (green: the fix works)
 *   6. post BOTH measured outcomes to /verify  -> StepStitch derives confirmed_fixed
 *
 * Both runs actually happen. Neither outcome is assumed — that is the whole point, and it is
 * why step 6 sends what steps 3 and 5 measured rather than a hardcoded `pre_passed: false`.
 *
 * It also plays by the CI referee's rules, like the generated workflow (template v3): the
 * reproduction is checked against the X-StepStitch-Script-SHA256 header before it runs, it
 * runs under this script's own Playwright config (retries 0, one worker), and the report
 * carries script_sha256 / changed_test_paths / template_version. Without those StepStitch
 * records `unverified_template`, never `confirmed_fixed`. A run that proves nothing (a timeout,
 * an app that is not there) is never reported as a failure: the script stops instead.
 *
 * Usage:
 *   STEPSTITCH_HOST=http://localhost:8000 \
 *   STEPSTITCH_VERIFY_TOKEN=ssa_… \
 *   TRACE_ID=trc_… \
 *   npm run verify
 *
 * The token should be a `verify`-scoped agent token from the console's Agents tab. It can
 * fetch a reproduction and post a verdict, and nothing else. Do not use your admin token.
 */
import { execFileSync } from "node:child_process"
import { createHash } from "node:crypto"
import { mkdirSync, rmSync, writeFileSync } from "node:fs"
import { createRequire } from "node:module"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"

import { answer } from "./outcome.mjs"

const HERE = dirname(fileURLToPath(import.meta.url))
// Playwright's own CLI, run by this same Node. Not `npx`: on Windows that is npx.cmd, which
// execFileSync cannot start without a shell. Resolved up front so a missing install stops
// the script here, instead of surfacing as a FAILED run and a false not_fixed verdict.
const PLAYWRIGHT_CLI = createRequire(join(HERE, "package.json")).resolve("@playwright/test/cli")
const HOST = process.env.STEPSTITCH_HOST || "http://localhost:8000"
const TOKEN = process.env.STEPSTITCH_VERIFY_TOKEN || process.env.STEPSTITCH_ADMIN_TOKEN
const TRACE_ID = process.env.TRACE_ID
const APP = process.env.TINY_TRANSFER_URL || "http://localhost:4173"

if (!TRACE_ID) {
  console.error("TRACE_ID is required — report a failure in the app first, then pass its id.")
  process.exit(2)
}
if (!TOKEN) {
  console.error("STEPSTITCH_VERIFY_TOKEN is required (issue one in the console's Agents tab).")
  process.exit(2)
}

const work = join(HERE, ".verify-run")
// The referee protocol this script speaks — the same report as the generated CI workflow's
// template version 3 (service/stepstitch_service/github_bridge/workflow.py).
const REFEREE_TEMPLATE_VERSION = 3

/**
 * fetch, minus connection pooling. Every request here is one-shot with a Playwright run
 * (seconds of idle time) between it and the next, which is exactly the pattern that
 * breaks keep-alive reuse: Node's fetch pools the socket, the server's idle timeout
 * (uvicorn's default is 5s) closes it while the reproduction runs, and the NEXT request
 * reuses the dead socket — `fetch failed / read ECONNRESET` on the final /verify POST,
 * after both runs measured correctly. `Connection: close` makes every request open a
 * fresh socket, which removes the race rather than retrying past it: the measured
 * outcomes are never re-run, so the report must simply be deliverable.
 */
function fetchOnce(url, init = {}) {
  return fetch(url, { ...init, headers: { ...(init.headers || {}), Connection: "close" } })
}

async function setBug(active) {
  const res = await fetchOnce(`${APP}/__bug`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ active }),
  })
  if (!res.ok) throw new Error(`could not toggle the bug: HTTP ${res.status}`)
  return (await res.json()).active
}

async function fetchReproduction() {
  const res = await fetchOnce(`${HOST}/api/stepstitch/v1/session/${TRACE_ID}/playwright`, {
    headers: { Authorization: `Bearer ${TOKEN}` },
  })
  if (!res.ok) {
    throw new Error(`could not fetch the reproduction: HTTP ${res.status}. ` +
      `Is TRACE_ID right, and does the token have the 'verify' scope?`)
  }
  const pinned = (res.headers.get("x-stepstitch-script-sha256") || "").toLowerCase()
  const code = (await res.json()).playwright_code
  const bytes = Buffer.from(code, "utf8")
  const actual = createHash("sha256").update(bytes).digest("hex")
  if (!pinned) throw new Error("StepStitch sent no X-StepStitch-Script-SHA256 header")
  if (actual !== pinned) {
    throw new Error(`the reproduction's sha256 (${actual}) does not match the pinned ` +
      `X-StepStitch-Script-SHA256 (${pinned}); not running it`)
  }
  return { bytes, sha256: actual }
}

/**
 * Run the reproduction and return whether it PASSED. A failed assertion is data, not an error.
 * A run that never reached an answer is an error: reporting it would invent a measurement.
 */
function runReproduction(label) {
  const report = join(work, "results.json")
  rmSync(report, { force: true })
  let exitedCleanly = true
  try {
    execFileSync(process.execPath,
      [PLAYWRIGHT_CLI, "test", "--config", join(work, "config.ts")],
      { cwd: HERE, stdio: "inherit" })
  } catch {
    exitedCleanly = false
  }
  const got = answer(report, exitedCleanly)
  if (got.why !== undefined) {
    throw new Error(`the ${label} run did not reach an answer, so nothing was reported: ${got.why}`)
  }
  console.log(`  ${label}: ${got.passed ? "PASSED" : "FAILED"}`)
  return got.passed
}

async function main() {
  console.log(`StepStitch host : ${HOST}`)
  console.log(`Application     : ${APP}`)
  console.log(`Trace           : ${TRACE_ID}\n`)

  const repro = await fetchReproduction()
  rmSync(work, { recursive: true, force: true })
  mkdirSync(join(work, "tests"), { recursive: true })
  writeFileSync(join(work, "tests", "repro.spec.ts"), repro.bytes)
  writeFileSync(join(work, "config.ts"),
    `import { defineConfig } from "@playwright/test"\n` +
    `export default defineConfig({ testDir: "./tests", workers: 1, retries: 0,\n` +
    `  reporter: [["line"], ["json", { outputFile: "./results.json" }]],\n` +
    `  timeout: 120000, use: { headless: true, trace: "off" } })\n`)

  console.log("1/2  RED — running the reproduction against the bug")
  await setBug(true)
  const prePassed = runReproduction("pre-fix")

  console.log("\n2/2  GREEN — applying the fix and running it again")
  await setBug(false)
  const postPassed = runReproduction("post-fix")

  console.log("\nReporting the measured outcomes to StepStitch…")
  // FixProof bindings: which code the two measurements are about. CI passes full 40-hex
  // commit ids (`git rev-parse HEAD`); when unset (a local run outside any repo) they
  // are simply omitted — the report still lands, and only proof EXPORT requires them.
  const body = {
    pre_passed: prePassed,
    post_passed: postPassed,
    fix_ref: "tiny-transfer-apply-fix",
    run_url: "https://example.test/ci/tiny-transfer/1",
    // The referee fields. The fix here is a runtime toggle (setBug(false)), so no file —
    // test or otherwise — changed between the two runs: the list is honestly empty.
    script_sha256: repro.sha256,
    changed_test_paths: [],
    template_version: REFEREE_TEMPLATE_VERSION,
  }
  if (process.env.BASE_COMMIT) body.base_commit = process.env.BASE_COMMIT
  if (process.env.FIX_COMMIT) body.fixed_commit = process.env.FIX_COMMIT
  const res = await fetchOnce(`${HOST}/api/stepstitch/v1/session/${TRACE_ID}/verify`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${TOKEN}` },
    body: JSON.stringify(body),
  })
  if (!res.ok) throw new Error(`/verify returned HTTP ${res.status}: ${await res.text()}`)
  const { verdict } = await res.json()

  console.log(`\n  pre_passed  = ${prePassed}   (false is what we want: the bug was real)`)
  console.log(`  post_passed = ${postPassed}   (true is what we want: the fix works)`)
  console.log(`  verdict     = ${verdict}`)

  rmSync(work, { recursive: true, force: true })
  await setBug(true) // leave the example broken, ready for the next run

  if (verdict !== "confirmed_fixed") {
    console.error(`\nExpected confirmed_fixed. Got ${verdict}.`)
    process.exit(1)
  }
  console.log("\nconfirmed_fixed — the failure shape is now Fixed on the board.")
}

main().catch((err) => {
  // Node's fetch reports transport problems as a bare "fetch failed"; the cause is where
  // the actual reason lives (ECONNREFUSED, DNS, TLS). Printing only the message sends you
  // looking in the wrong place.
  console.error(`\n${err.message}`)
  if (err.cause) console.error(`  cause: ${err.cause.message ?? err.cause}`)
  process.exit(1)
})
