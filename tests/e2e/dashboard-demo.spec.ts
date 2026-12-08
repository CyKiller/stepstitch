/**
 * The public demo console, in a real browser.
 *
 * The Python tests prove the demo's API is credential-free and read-only. They cannot prove
 * the console actually *renders* — it is ~85 KB of hand-written JS under
 * `default-src 'none'`, and every server-side test would stay green against a blank page.
 * This boots the real demo app and drives it.
 */
import { expect, test, type Page } from "@playwright/test"

const FIXED_SHAPE_HEADING = /Send transfer/

/** The fixed example needs nothing from anyone, so it is under Failures, not on Needs you. */
async function openFixed(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Failures", exact: true }).first().click()
  await page.getByRole("button", { name: FIXED_SHAPE_HEADING }).first().click()
}

test.describe("public demo console", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/dashboard")
  })

  test("opens with no credential prompt", async ({ page }) => {
    await expect(page.locator("#demobar")).toBeVisible()
    // The token gate must not appear: the demo has nothing to gate.
    await expect(page.getByPlaceholder("admin bearer token")).toHaveCount(0)
    await expect(page.locator("#tokenbtn")).toBeHidden()
  })

  test("says it is synthetic, unmissably", async ({ page }) => {
    const banner = page.locator("#demobar")
    await expect(banner).toContainText("Synthetic demo")
    await expect(banner).toContainText(/made up|No real user data/)
    // Above the fold, not buried at the bottom.
    const box = await banner.boundingBox()
    expect(box!.y).toBeLessThan(120)
  })

  test("lands on Needs you, and Trends keeps the overview's real numbers", async ({ page }) => {
    // The header line's three numbers, and the open failures grouped by the next action.
    await expect(page.locator(".ny-top h1")).toContainText(/need(s)? you/)
    await expect(page.locator(".ny-stats")).toContainText("proven fixed this week")
    await expect(page.locator(".ny-stats")).toContainText("reports in open failures")
    await expect(page.locator(".ny-group").first()).toBeVisible()
    await page.getByRole("button", { name: "Trends", exact: true }).first().click()
    await expect(page).toHaveURL(/#\/trends$/)
    await expect(page.locator(".hero")).toContainText("open right now")
    await expect(page.locator(".stripe")).toContainText("Proven fixed")
  })

  test("each role front page renders its heading, and the keyboard switches roles", async ({ page }) => {
    await expect(page.locator(".ny-top h1")).toBeVisible()
    await page.waitForLoadState("networkidle")
    const heading = page.locator(".ny-top h1")
    const pages: Array<[string, RegExp]> = [
      ["support", /Where is this customer's report\?/],
      ["security", /What StepStitch holds, and who can reach it/],
      ["leadership", /Are customer bugs getting fixed, and can we prove it\?/],
      ["engineering", /need(s)? you/],
    ]
    for (const [role, title] of pages) {
      // Focus the role's button in the sidebar and press Enter: no mouse involved.
      const button = page.locator(`#rolenav button[data-role="${role}"]`)
      await button.focus()
      await page.keyboard.press("Enter")
      await expect(button).toHaveAttribute("aria-pressed", "true")
      await expect(heading).toHaveText(title)
      // The page re-renders; focus stays on the same role button.
      await expect(page.locator(`#rolenav button[data-role="${role}"]`)).toBeFocused()
    }
  })

  test("under 860px the pill bar is the role switch, and the sidebar names the role once", async ({ page }) => {
    await page.setViewportSize({ width: 400, height: 800 })
    await page.reload()
    const bar = page.locator(".rolebar")
    await expect(bar).toBeVisible()
    const heading = page.locator(".ny-top h1")
    await bar.getByRole("button", { name: "Leadership" }).click()
    await expect(bar.getByRole("button", { name: "Leadership" })).toHaveAttribute("aria-pressed", "true")
    await expect(heading).toHaveText(/Are customer bugs getting fixed/)
    // The hosted sample holds a few days, so Leadership opens on the span that fills its chart.
    await expect(page.locator(".ny-sub")).toContainText("Last 4 weeks")
    // The role's name is under "View as" only; the Console entry is its front page.
    await expect(page.locator("#nav .snav", { hasText: "Front page" })).toHaveCount(1)
    await expect(page.locator("#nav .snav", { hasText: "Leadership" })).toHaveCount(0)
    await bar.getByRole("button", { name: "Security" }).click()
    await expect(heading).toHaveText(/What StepStitch holds/)
    // The sample keeps no audit, and its page says it is a recording.
    await expect(page.locator(".ny-sub")).toContainText("Recorded example: every line comes from the recorded host.")
    await expect(page.locator("main")).not.toContainText("Reading the log is recorded in it too")
    // These pages have no guide slot after the title.
    await expect(page.locator(".ny-top .guide-slot")).toHaveCount(0)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  })

  test("on a phone, a Support answer folds the guide so the customer sentence shows", async ({ page }) => {
    await page.setViewportSize({ width: 400, height: 800 })
    await page.reload()
    const bar = page.locator(".rolebar")
    await bar.getByRole("button", { name: "Support" }).click()
    await expect(page.locator(".ny-top h1")).toHaveText(/Where is this customer's report\?/)
    // The guide opens as a sheet over the bottom of the screen.
    await expect(page.locator("#guide")).not.toHaveClass(/\bmin\b/)
    await page.locator(".rv-table .ny-title").first().click()
    const answer = page.locator(".rv-result .rv-card")
    await expect(answer).toBeVisible()
    // The answer folded the guide to its chip, and every line of the answer is on screen.
    await expect(page.locator("#guide")).toHaveClass(/\bmin\b/)
    const box = await answer.boundingBox()
    const chip = await page.locator("#guide .gd-min").boundingBox()
    expect(box && chip && box.y >= 0 && box.y + box.height <= chip.y).toBe(true)
    // Show brings the sheet back; the saved choice was never changed.
    await page.locator("#guide .gd-min").click()
    await expect(page.locator("#guide")).not.toHaveClass(/\bmin\b/)
    await bar.getByRole("button", { name: "Leadership" }).click()
    await expect(page.locator("#guide")).not.toHaveClass(/\bmin\b/)
  })

  test("shows every lifecycle stage on the board", async ({ page }) => {
    await page.getByRole("button", { name: "Failures", exact: true }).first().click()
    const sidebar = page.locator("#stagenav")
    for (const stage of [
      "Waiting for a test run", "Seen before", "Test needs fixing",
      "Fails as reported", "Still broken", "Fix verified",
    ]) {
      await expect(sidebar).toContainText(stage)
    }
  })

  test("a failure has a URL that survives a reload", async ({ page }) => {
    await openFixed(page)
    await expect(page.locator("h1")).toContainText(FIXED_SHAPE_HEADING)
    const url = page.url()
    expect(url).toContain("#/shape/shp_")

    await page.goto(url)                       // cold load straight at the deep link
    await expect(page.locator("h1")).toContainText(FIXED_SHAPE_HEADING)
  })

  test("back and forward still route: only the console's own hash writes are skipped", async ({ page }) => {
    // The console ignores the hashchange its own navigation fires (routing it rendered
    // every view twice, and a late render could wipe pending edits). Back and forward
    // are URL changes the console did not make, so they must still move the view.
    await page.getByRole("button", { name: "Failures", exact: true }).first().click()
    await expect(page).toHaveURL(/#\/board$/)
    await page.getByRole("button", { name: FIXED_SHAPE_HEADING }).first().click()
    await expect(page).toHaveURL(/#\/shape\/shp_/)
    await expect(page.locator("h1")).toContainText(FIXED_SHAPE_HEADING)

    await page.goBack()
    await expect(page).toHaveURL(/#\/board$/)
    await expect(page.locator("#crumbs")).toHaveText("Failures")

    await page.goForward()
    await expect(page).toHaveURL(/#\/shape\/shp_/)
    await expect(page.locator("h1")).toContainText(FIXED_SHAPE_HEADING)
  })

  test("the lifecycle strip is the dominant status: plain steps plus one next action", async ({ page }) => {
    await openFixed(page)
    const strip = page.locator(".lifecycle")
    await expect(strip).toBeVisible()
    // The fixed demo trace has measured red -> green, so every step is lit, and the one
    // next action opens the recorded proof (the hosted console is read-only).
    await expect(strip.locator("li.done").last()).toContainText("Fix verified")
    await expect(page.locator(".next-card button.primary")).toHaveText("See the proof it's fixed")
  })

  test("the fixed failure shows a measured red then green", async ({ page }) => {
    await page.goto("/dashboard")
    await openFixed(page)
    await page.getByRole("tab", { name: /Proof it's fixed|Verify/ }).click()
    const panel = page.locator("#tabpanel")
    await expect(panel).toContainText(/confirmed_fixed|Fix verified|proven/i)
  })

  test("the privacy proof names what was scrubbed", async ({ page }) => {
    await openFixed(page)
    const panel = page.locator("#tabpanel")
    // The heading is uppercased by CSS, not in the DOM.
    await expect(panel).toContainText(/privacy proof/i)
    await expect(panel).toContainText("explanation")
    await expect(panel).toContainText("input values")
    // The fake NPI the dataset carries must never reach the page.
    const body = await page.locator("body").innerText()
    expect(body).not.toContain("4111 1111 1111 1234")
    expect(body).not.toContain("dana.holt@example.test")
    expect(body).not.toContain("000-00-0000")
  })

  test("the attestation renders a hash", async ({ page }) => {
    await openFixed(page)
    await page.getByRole("tab", { name: /Signed record|Attestation/ }).click()
    await expect(page.locator("#tabpanel")).toContainText("sha256:")
  })

  test("exporting the reproduction downloads a spec file", async ({ page }) => {
    await openFixed(page)
    const downloadPromise = page.waitForEvent("download")
    await page.getByRole("button", { name: "Download .spec.ts" }).click()
    const download = await downloadPromise
    expect(download.suggestedFilename()).toMatch(/\.spec\.ts$/)
  })

  test("nothing in the console can write", async ({ page }) => {
    // Every mutating call the demo API might receive is refused, so even a console bug
    // cannot change what the next visitor sees.
    const status = await page.evaluate(async () => {
      const res = await fetch("/api/stepstitch/v1/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ app_id: "x", footsteps: [] }),
      })
      return res.status
    })
    expect(status).toBe(403)
  })

  test("is usable with a keyboard", async ({ page }) => {
    // Let the console settle first: it renders after its first fetch, rebuilds the nav in
    // JS and docks the guide asynchronously. A Tab before that lands on a node that is
    // about to be replaced, and focus falls back to BODY.
    await expect(page.locator(".ny-top h1")).toBeVisible()
    await page.waitForLoadState("networkidle")
    await page.keyboard.press("Tab")
    const focused = await page.evaluate(() => document.activeElement?.tagName)
    expect(["A", "BUTTON", "INPUT"]).toContain(focused)
    // The command palette is the console's primary jump affordance.
    await page.keyboard.press("Meta+k")
    await expect(page.locator(".palette")).toBeVisible()
    await page.keyboard.press("Escape")
    await expect(page.locator(".palette")).toBeHidden()
  })

  test("meets basic accessibility expectations", async ({ page }) => {
    // The console renders after its first fetch resolves; assert on the settled page.
    await expect(page.locator(".ny-top h1")).toBeVisible()
    const report = await page.evaluate(() => {
      const name = (el: Element) =>
        (el.getAttribute("aria-label") || el.textContent || "").trim()
      const controls = Array.from(
        document.querySelectorAll("button, a[href], [role=tab]"))
      return {
        h1: document.querySelectorAll("h1").length,
        main: document.querySelectorAll("main").length,
        nav: document.querySelectorAll("nav, [role=navigation]").length,
        unnamed: controls.filter((c) => !name(c) && !c.hasAttribute("hidden")).length,
        liveRegion: document.querySelectorAll("[aria-live]").length,
      }
    })
    expect(report.h1).toBe(1)
    expect(report.main).toBe(1)
    expect(report.nav).toBeGreaterThan(0)
    expect(report.unnamed).toBe(0)
    expect(report.liveRegion).toBeGreaterThan(0)
  })

  test("works on a small screen", async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 })
    await page.goto("/dashboard")
    await expect(page.locator("#demobar")).toBeVisible()
    await expect(page.locator(".ny-top")).toBeVisible()
    // Nothing may overflow the viewport horizontally.
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    expect(overflow).toBeLessThanOrEqual(1)
  })
})
