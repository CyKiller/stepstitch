#!/usr/bin/env node
/**
 * SDK overhead benchmark: what the StepStitch SDK costs a page, next to a DOM recorder.
 *
 *   cd benchmarks/sdk-overhead && npm ci && npx playwright-core install chromium
 *   (cd ../.. && npm ci && npm run build)          # the SDK under test is the repo's dist/
 *   node run.mjs [--runs 5] [--seconds 6] [--json]
 *
 * One page, one seeded workload, three variants, each in a fresh browser context:
 *   none        the page alone (the baseline every other number is measured against)
 *   stepstitch  the SDK from this repo's dist/, consent granted, default settings
 *   rrweb       rrweb's record() with default settings, keeping every event in memory,
 *               which is how session-replay tools that build on it capture a page
 *
 * The workload is a 1,000-row table that keeps changing (cells, classes, rows added and
 * removed every 16 ms) while the driver clicks buttons and types into fields. Measured from
 * before navigation to the end of the workload, via the Chrome DevTools Protocol:
 *   main-thread task time, script time, long tasks (>50 ms), JS heap after GC, and the bytes
 *   each variant holds as its capture. Medians over --runs. Run it yourself: the numbers
 *   are only as good as this machine, this page and these defaults, and all three are here.
 */
import { chromium } from "playwright-core"
import { readFileSync, readdirSync } from "node:fs"
import { gzipSync } from "node:zlib"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"

const HERE = dirname(fileURLToPath(import.meta.url))
const REPO = join(HERE, "..", "..")
const SDK_DIST = join(REPO, "dist")
// rrweb does not export its package.json, so it is located on disk (installed by npm ci here).
const RRWEB_DIR = join(HERE, "node_modules", "rrweb")
const RRWEB_BUNDLE = join(RRWEB_DIR, "dist", "rrweb.umd.min.cjs")
const RRWEB_VERSION = JSON.parse(readFileSync(join(RRWEB_DIR, "package.json"), "utf8")).version
const SDK_VERSION = JSON.parse(readFileSync(join(REPO, "package.json"), "utf8")).version

const args = process.argv.slice(2)
const flag = (name, fallback) => {
  const i = args.indexOf(`--${name}`)
  return i >= 0 ? Number(args[i + 1]) : fallback
}
const RUNS = flag("runs", 5)
const SECONDS = flag("seconds", 6)
const AS_JSON = args.includes("--json")
const ORIGIN = "http://bench.test"

// --- the page ------------------------------------------------------------------------------

const CAPTURE = {
  none: `<script>window.__capture = () => ""; window.__ready = true</script>`,
  stepstitch: `<script type="module">
    import { StepStitchTracker } from "/sdk/index.js"
    const tracker = new StepStitchTracker({ appId: "bench" })
    tracker.grantConsent("bench")
    window.__capture = () => JSON.stringify(tracker.getTrace())
    window.__ready = true
  </script>`,
  rrweb: `<script src="/rrweb.js"></script>
  <script>
    const events = []
    rrweb.record({ emit(event) { events.push(event) } })
    window.__capture = () => JSON.stringify(events)
    window.__ready = true
  </script>`,
}

function page(variant) {
  const rows = Array.from({ length: 1000 }, (_, r) =>
    `<tr id="r${r}">${Array.from({ length: 5 }, (_, c) => `<td>cell ${r}-${c}</td>`).join("")}</tr>`,
  ).join("")
  const buttons = Array.from({ length: 20 }, (_, i) =>
    `<button data-testid="action-${i}" onclick="this.dataset.n=(+this.dataset.n||0)+1">Action ${i}</button>`,
  ).join("")
  const inputs = Array.from({ length: 10 }, (_, i) =>
    `<label>Field ${i} <input data-testid="field-${i}" name="field-${i}"></label>`,
  ).join("")
  return `<!doctype html><html><head><meta charset="utf-8"><title>bench</title>
<style>td{padding:2px 6px}.hot{background:#fe9}</style></head><body>
<nav>${buttons}</nav><form onsubmit="return false">${inputs}</form>
<table><tbody id="grid">${rows}</tbody></table>
<script>
  // Seeded, so every variant sees the same sequence of mutations.
  let seed = 42
  const rand = () => (seed = (seed * 1664525 + 1013904223) >>> 0) / 2 ** 32
  window.__longTasks = []
  new PerformanceObserver((list) => {
    for (const e of list.getEntries()) window.__longTasks.push(e.duration)
  }).observe({ type: "longtask", buffered: true })
  window.__runWorkload = (ms) => new Promise((resolve) => {
    const grid = document.getElementById("grid")
    const end = performance.now() + ms
    let next = 1000
    const tick = setInterval(() => {
      const rows = grid.rows
      for (let i = 0; i < 40; i++) {
        const row = rows[Math.floor(rand() * rows.length)]
        row.cells[Math.floor(rand() * 5)].textContent = "v" + Math.floor(rand() * 1e6)
      }
      for (let i = 0; i < 10; i++) rows[Math.floor(rand() * rows.length)].classList.toggle("hot")
      const tr = document.createElement("tr")
      tr.innerHTML = "<td>new " + next++ + "</td><td></td><td></td><td></td><td></td>"
      grid.appendChild(tr)
      grid.removeChild(rows[Math.floor(rand() * (rows.length - 1))])
      if (performance.now() >= end) { clearInterval(tick); resolve() }
    }, 16)
  })
</script>
${CAPTURE[variant]}
</body></html>`
}

function serve(route, variant) {
  const url = new URL(route.request().url())
  if (url.pathname === "/") {
    return route.fulfill({ contentType: "text/html", body: page(variant) })
  }
  if (url.pathname === "/rrweb.js") {
    return route.fulfill({ contentType: "text/javascript", body: readFileSync(RRWEB_BUNDLE) })
  }
  if (url.pathname.startsWith("/sdk/")) {
    const file = join(SDK_DIST, url.pathname.slice("/sdk/".length))
    return route.fulfill({ contentType: "text/javascript", body: readFileSync(file) })
  }
  return route.fulfill({ status: 404, body: "" })
}

// --- one measured run ----------------------------------------------------------------------

async function measure(browser, variant) {
  const context = await browser.newContext()
  const tab = await context.newPage()
  await tab.route(`${ORIGIN}/**`, (route) => serve(route, variant))
  const cdp = await context.newCDPSession(tab)
  await cdp.send("Performance.enable")
  const metric = async () => {
    const { metrics } = await cdp.send("Performance.getMetrics")
    return Object.fromEntries(metrics.map((m) => [m.name, m.value]))
  }

  const before = await metric()
  await tab.goto(`${ORIGIN}/`)
  await tab.waitForFunction(() => window.__ready === true)

  // The user's part of the workload runs alongside the page's own mutations.
  const work = tab.evaluate((ms) => window.__runWorkload(ms), SECONDS * 1000)
  let seed = 7
  const rand = () => (seed = (seed * 1664525 + 1013904223) >>> 0) / 2 ** 32
  for (let i = 0; i < 60; i++) {
    await tab.click(`[data-testid="action-${Math.floor(rand() * 20)}"]`)
    if (i % 3 === 0) {
      await tab.fill(`[data-testid="field-${Math.floor(rand() * 10)}"]`, `synthetic ${i}`)
    }
  }
  await work

  const after = await metric()
  await cdp.send("HeapProfiler.enable")
  await cdp.send("HeapProfiler.collectGarbage")
  const heap = (await metric()).JSHeapUsedSize
  const captured = await tab.evaluate(() => new TextEncoder().encode(window.__capture()).length)
  const longTasks = await tab.evaluate(() => window.__longTasks)
  await context.close()
  return {
    taskMs: (after.TaskDuration - before.TaskDuration) * 1000,
    scriptMs: (after.ScriptDuration - before.ScriptDuration) * 1000,
    longTasks: longTasks.length,
    longTaskMs: longTasks.reduce((a, b) => a + b, 0),
    heapBytes: heap,
    capturedBytes: captured,
  }
}

const median = (xs) => {
  const s = [...xs].sort((a, b) => a - b)
  const m = Math.floor(s.length / 2)
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2
}

function gz(paths) {
  return gzipSync(Buffer.concat(paths.map((p) => readFileSync(p))), { level: 9 }).length
}

// --- main ----------------------------------------------------------------------------------

const browser = await chromium.launch()
const variants = ["none", "stepstitch", "rrweb"]
const raw = Object.fromEntries(variants.map((v) => [v, []]))
// Interleaved, so drift on the machine (thermal, background work) lands on every variant.
for (let r = 0; r < RUNS; r++) {
  for (const v of variants) raw[v].push(await measure(browser, v))
}
const chromiumVersion = browser.version()
await browser.close()

const keys = ["taskMs", "scriptMs", "longTasks", "longTaskMs", "heapBytes", "capturedBytes"]
const med = Object.fromEntries(variants.map((v) =>
  [v, Object.fromEntries(keys.map((k) => [k, median(raw[v].map((x) => x[k]))]))]))
const sdkFiles = readdirSync(SDK_DIST).filter((f) => f.endsWith(".js")).map((f) => join(SDK_DIST, f))
const result = {
  generated_at: new Date().toISOString(),
  runs: RUNS,
  workload_seconds: SECONDS,
  versions: { stepstitch: SDK_VERSION, rrweb: RRWEB_VERSION, chromium: chromiumVersion },
  library_gzip_bytes: { stepstitch: gz(sdkFiles), rrweb: gz([RRWEB_BUNDLE]) },
  median: med,
  // Main-thread task time includes layout and paint of a page that never stops changing,
  // so it swings between runs on a busy machine. The range is published beside the median
  // so no one mistakes a difference inside it for a measurement.
  task_ms_range: Object.fromEntries(variants.map((v) => {
    const xs = raw[v].map((x) => x.taskMs)
    return [v, [Math.min(...xs), Math.max(...xs)]]
  })),
  added_over_baseline: Object.fromEntries(["stepstitch", "rrweb"].map((v) => [v, {
    taskMs: med[v].taskMs - med.none.taskMs,
    scriptMs: med[v].scriptMs - med.none.scriptMs,
    longTasks: med[v].longTasks - med.none.longTasks,
    heapBytes: med[v].heapBytes - med.none.heapBytes,
  }])),
  raw,
}

if (AS_JSON) {
  console.log(JSON.stringify(result, null, 2))
} else {
  const ms = (x) => `${x.toFixed(0)} ms`
  const kb = (x) => `${(x / 1024).toFixed(1)} KB`
  const add = result.added_over_baseline
  console.log(`SDK overhead, median of ${RUNS} runs, ${SECONDS}s workload`)
  console.log(`StepStitch ${SDK_VERSION} vs rrweb ${RRWEB_VERSION}\n`)
  console.log("| | StepStitch | rrweb |")
  console.log("|---|---|---|")
  console.log(`| Main-thread time added | ${ms(add.stepstitch.taskMs)} | ${ms(add.rrweb.taskMs)} |`)
  console.log(`| Script time added | ${ms(add.stepstitch.scriptMs)} | ${ms(add.rrweb.scriptMs)} |`)
  console.log(`| Long tasks added | ${add.stepstitch.longTasks} | ${add.rrweb.longTasks} |`)
  console.log(`| JS heap added (after GC) | ${kb(add.stepstitch.heapBytes)} | ${kb(add.rrweb.heapBytes)} |`)
  console.log(`| Capture held in memory | ${kb(med.stepstitch.capturedBytes)} | ${kb(med.rrweb.capturedBytes)} |`)
  console.log(`| Library size (gzip) | ${kb(result.library_gzip_bytes.stepstitch)} | ${kb(result.library_gzip_bytes.rrweb)} |`)
  const range = (v) => result.task_ms_range[v].map((x) => x.toFixed(0)).join("–")
  console.log(`\nMain-thread time per run (ms): page alone ${range("none")}, ` +
    `StepStitch ${range("stepstitch")}, rrweb ${range("rrweb")}.`)
  console.log("A difference inside those ranges is noise, not a measurement.")
}
