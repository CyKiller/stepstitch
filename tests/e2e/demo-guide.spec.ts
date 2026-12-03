/**
 * The guided demo loop, end to end, against a REAL `stepstitch start --demo` host.
 *
 * The console's guide walks a first-time visitor through the whole product: open the
 * customer's failure, run the generated test 5 times (it must fail every time), apply a
 * real one-line fix as a git commit in the demo app, verify it (5 passes plus the hidden
 * check), and download the signed proof. Server-side tests pin each endpoint and the
 * browser smoke renders the recorded sample, but nothing else proves the buttons drive
 * the real loop, so this spec does. The proof it downloads is then checked offline with
 * the shipped `stepstitch proof verify`, exactly as the guide tells a visitor to.
 *
 * One serial test on purpose: the real loop runs Playwright 5 times and the hidden check
 * twice (minutes, not seconds), and CI time stays bounded by running it once. The
 * keyboard pass is part of the same run: every step is walked with Tab and Enter only.
 *
 * Command resolution: STEPSTITCH_CLI is the command line that runs the CLI, split on
 * spaces (default "stepstitch", which is on PATH after `pip install ./service[local]`
 * in CI). Locally, for example:
 *   STEPSTITCH_CLI="/path/to/python -m stepstitch_service.cli" PYTHONPATH=service
 */
import { expect, test, type Page } from "@playwright/test"
import { execFile, spawn, type ChildProcess } from "node:child_process"
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import { promisify } from "node:util"

const run = promisify(execFile)

const PORT = 8351
const HOST = `http://127.0.0.1:${PORT}`
const REPO_ROOT = process.cwd() // `npm run test:demo-console` runs from the repo root
const CLI = (process.env.STEPSTITCH_CLI || "stepstitch").split(/\s+/).filter(Boolean)
const [CLI_BIN = "stepstitch", ...CLI_ARGS] = CLI

let host: ChildProcess | undefined
let workDir = ""
let hostLog = ""
let adminToken = ""

async function waitForHealthz(): Promise<void> {
  const deadline = Date.now() + 120_000
  while (Date.now() < deadline) {
    if (host && host.exitCode !== null) {
      throw new Error(`the host exited early (code ${host.exitCode}):\n${hostLog}`)
    }
    try {
      if ((await fetch(`${HOST}/healthz`)).ok) return
    } catch {
      /* not up yet */
    }
    await new Promise((r) => setTimeout(r, 400))
  }
  throw new Error(`the demo host never became healthy on ${HOST}:\n${hostLog}`)
}

test.beforeAll(async () => {
  workDir = fs.mkdtempSync(path.join(os.tmpdir(), "stepstitch-guide-"))
  const child = spawn(
    CLI_BIN,
    [...CLI_ARGS, "start", "--demo", "--no-browser", "--port", String(PORT)],
    {
      // The demo keeps its files in .stepstitch/demo under the working folder.
      cwd: workDir,
      env: {
        ...process.env,
        // The demo runner uses this folder's @playwright/test, so nothing is installed.
        STEPSTITCH_RUNNER_DIR: REPO_ROOT,
      },
      stdio: ["ignore", "pipe", "pipe"],
      // Own process group on POSIX, so teardown can signal the whole group. (The demo
      // bank is a thread inside the host, so this is belt-and-braces for the runner's
      // node/browser children.)
      detached: process.platform !== "win32",
    },
  )
  host = child
  child.stdout?.on("data", (d) => { hostLog += String(d) })
  child.stderr?.on("data", (d) => { hostLog += String(d) })
  await waitForHealthz()
  const m = /Dashboard:\s+http:\/\/127\.0\.0\.1:\d+\/dashboard#ss=(\S+)/.exec(hostLog)
  if (!m) throw new Error(`no dashboard link in the host banner:\n${hostLog}`)
  adminToken = m[1] ?? ""
})

test.afterAll(async () => {
  if (host && host.exitCode === null && host.pid) {
    const exited = new Promise<void>((resolve) => host!.once("exit", () => resolve()))
    if (process.platform === "win32") {
      // SIGTERM does not reach a Windows child's tree; take the whole tree down.
      await run("taskkill", ["/pid", String(host.pid), "/t", "/f"]).catch(() => undefined)
    } else {
      try { process.kill(-host.pid, "SIGTERM") } catch { host.kill("SIGTERM") }
    }
    await Promise.race([exited, new Promise((r) => setTimeout(r, 15_000))])
  }
  if (workDir) fs.rmSync(workDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 })
})

/**
 * Tab (never click, never focus()) until focus lands on the guide's primary button, and
 * return its label. The guide's primary is the first focus stop after the page title, so
 * this stays short; the bound only keeps a regression from looping forever.
 */
async function tabToGuidePrimary(page: Page, label: string | RegExp): Promise<void> {
  // The guide re-renders after every step. Wait until the button this Tab walk is meant to
  // reach is on screen and enabled, so focus never lands on the previous render's button.
  const target = page.locator("#guide").getByRole("button", { name: label }).first()
  await expect(target).toBeVisible({ timeout: 60_000 })
  await expect(target).toBeEnabled({ timeout: 60_000 })
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur())
  for (let i = 0; i < 40; i++) {
    await page.keyboard.press("Tab")
    const focused = await page.evaluate(() => {
      const a = document.activeElement as HTMLElement | null
      const inGuide = !!a && !!a.closest("#guide")
      return { inGuide, text: a ? (a.textContent || "").trim() : "", cls: a ? a.className : "" }
    })
    if (focused.inGuide && /\bprimary\b/.test(focused.cls)) {
      expect(focused.text).toMatch(label)
      return
    }
  }
  throw new Error(`Tab never reached the guide's primary button (${String(label)})`)
}

test("the guide walks the real loop: red 5 of 5, fix, green 5 of 5 + hidden check, proof verifies", async ({ page }) => {
  test.setTimeout(10 * 60_000)
  const downloadDir = path.join(workDir, "downloads")
  fs.mkdirSync(downloadDir)

  await page.goto(`${HOST}/dashboard#ss=${adminToken}`)
  const guide = page.locator("#guide")
  await expect(guide.getByRole("heading", { name: "Getting started" })).toBeVisible({ timeout: 60_000 })
  for (const title of [
    "A customer hit this bug",
    "Run the test StepStitch wrote",
    "Apply the fix and verify it",
    "Check the signed proof",
  ]) {
    await expect(guide.getByText(title, { exact: true })).toBeVisible()
  }

  // Step 1, by keyboard: Tab to the guide's primary, Enter opens the customer's failure.
  await tabToGuidePrimary(page, "Open the failure")
  await page.keyboard.press("Enter")

  // Step 2, by keyboard: the test must fail every time, because the bug is still in the
  // app. (The first run may need the runner check to settle, so wait until the button is
  // there and enabled before Tab-and-Enter.)
  const runTest = guide.getByRole("button", { name: "Run the test 5 times" })
  await expect(runTest).toBeVisible({ timeout: 120_000 })
  await expect(runTest).toBeEnabled({ timeout: 120_000 })
  await tabToGuidePrimary(page, "Run the test 5 times")
  await page.keyboard.press("Enter")
  await expect(guide.getByText(/Failed 5 of 5/).first()).toBeVisible({ timeout: 8 * 60_000 })

  // "Needs you", by keyboard, once: the red test now waits in "Ready for a fix", every
  // control on the view is a Tab stop with a visible focus ring, and Enter on the row's
  // button runs the failure page's own next action (copy the packet for an agent).
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"], { origin: HOST })
  await page.locator("#nav").getByRole("button", { name: /Needs you/ }).click()
  const ready = page.locator(".ny-group", { hasText: "Ready for a fix" })
  await expect(ready).toBeVisible({ timeout: 30_000 })
  await expect(ready.locator(".ny-why")).toHaveText(/Failed 5 of 5/)
  await page.waitForLoadState("networkidle")
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur())
  const stops: string[] = []
  for (let i = 0; i < 40 && !stops.includes("Copy for agent"); i++) {
    await page.keyboard.press("Tab")
    const f = await page.evaluate(() => {
      const a = document.activeElement as HTMLElement | null
      if (!a || !a.closest(".ny")) return null
      const ring = getComputedStyle(a).outlineStyle
      return { text: (a.textContent || "").trim(), ring, inGuide: !!a.closest("#guide") }
    })
    if (!f || f.inGuide) continue
    expect(f.ring, `no visible focus on ${f.text}`).not.toBe("none")
    stops.push(f.text)
  }
  expect(stops).toContain("Copy for agent")
  await page.keyboard.press("Enter")
  await expect(ready.getByRole("button", { name: "Copied" })).toBeVisible({ timeout: 15_000 })

  // Back to the failure through the guide, by keyboard.
  await tabToGuidePrimary(page, "Open the failure")
  await page.keyboard.press("Enter")
  await expect(page.locator(".next-card")).toBeVisible({ timeout: 30_000 })
  await expect(guide.getByRole("button", { name: "Apply the fix" })).toBeEnabled({ timeout: 30_000 })

  // Steps 3 and 4, also by keyboard: apply the fix, verify it, download the proof.
  await tabToGuidePrimary(page, "Apply the fix")
  await page.keyboard.press("Enter")
  await expect(guide.getByText(/Committed [0-9a-f]{7} in the demo app/)).toBeVisible({ timeout: 60_000 })

  await tabToGuidePrimary(page, "Verify the fix")
  await page.keyboard.press("Enter")
  await expect(guide.getByText(/Passed 5 of 5/).first()).toBeVisible({ timeout: 8 * 60_000 })
  await expect(guide.getByText(/Hidden check passed/).first()).toBeVisible()

  await tabToGuidePrimary(page, "Download the proof")
  const [download] = await Promise.all([
    page.waitForEvent("download", { timeout: 60_000 }),
    page.keyboard.press("Enter"),
  ])
  const proofFile = path.join(downloadDir, "fixproof.json")
  await download.saveAs(proofFile)
  expect(download.suggestedFilename()).toBe("fixproof.json")
  // The guide has reached its end: all four steps done, and it offers what comes next.
  await expect(guide.getByText("4 of 4")).toBeVisible({ timeout: 30_000 })
  await expect(guide.getByText("You've seen the whole loop. What next?")).toBeVisible()

  // The proof checks offline against the policy the demo wrote, with the shipped command.
  const policy = path.join(workDir, ".stepstitch", "demo", "proof-policy.json")
  expect(fs.existsSync(policy)).toBe(true)
  // The guide's command names that policy by its full path, so it runs from wherever the
  // browser saved fixproof.json, and starts with npx (no `stepstitch` on PATH after npx).
  const shown = (await guide.locator(".gd-finish code").textContent()) ?? ""
  expect(shown).toBe(`npx stepstitch proof verify fixproof.json --policy "${policy}"`)
  const { stdout } = await run(
    CLI_BIN,
    [...CLI_ARGS, "proof", "verify", proofFile, "--policy", policy],
    { env: process.env, timeout: 120_000 },
  )
  // exit 0 is run()'s resolution (non-zero rejects); the verdict line is the stable token.
  expect(stdout).toMatch(/proof verified \((\d+)\/\1 checks passed\)/)
})
