// Capture the console screenshots in docs/images from the hosted sample.
//
// Start the sample first (it needs no database, tokens or environment):
//   PYTHONPATH="service:server" python -m uvicorn server.demo_app:app --host 127.0.0.1 --port 8020
// (on Windows the PYTHONPATH separator is ";"), then from the repo root:
//   node scripts/docs/screenshots.mjs [baseUrl] [deviceScaleFactor]
//
// Writes docs/images/console-<page>-<dark|light>.png at 1440x900. Pages: engineering,
// support (after looking up one recent report), security, leadership, failure (the fixed
// sample failure, with its lifecycle strip and the measured red then green).
// Then shrink them with: python scripts/docs/optimize_pngs.py
import { chromium } from "playwright"
import path from "node:path"
import { fileURLToPath } from "node:url"

const BASE = process.argv[2] || "http://127.0.0.1:8020"
const SCALE = Number(process.argv[3] || 2)
const OUT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../docs/images")

async function settle(page) {
  await page.waitForLoadState("networkidle")
  // The console lays a 2% film-grain overlay over the page. It is invisible at README size
  // but makes every dark PNG several times larger, so the captures leave it out.
  await page.addStyleTag({ content: ".grain{display:none!important}" })
  await page.evaluate(() => document.fonts && document.fonts.ready)
  await page.waitForTimeout(400)
}

async function role(page, name) {
  await page.locator(`#rolenav button[data-role="${name}"]`).click()
  await settle(page)
}

const PAGES = {
  async engineering(page) {
    await role(page, "engineering")
  },
  async support(page) {
    await role(page, "support")
    // Look up the newest recent report, as a support agent would.
    await page.locator(".rv-table tbody tr button.ny-title").first().click()
    await page.locator(".rv-result dl.rv-kv").waitFor()
    await page.evaluate(() => window.scrollTo(0, 0))
    await settle(page)
  },
  async security(page) {
    await role(page, "security")
  },
  async leadership(page) {
    await role(page, "leadership")
  },
  async failure(page) {
    await role(page, "engineering")
    await page.getByRole("button", { name: "Failures", exact: true }).first().click()
    await page.getByRole("button", { name: /Send transfer/ }).first().click()
    await page.locator(".lifecycle").waitFor()
    await page.getByRole("tab", { name: /Proof it's fixed|Verify/ }).click()
    await settle(page)
    await page.evaluate(() => window.scrollTo(0, 0))
  },
}

const browser = await chromium.launch()
// One context for both schemes: the scheme is switched with emulateMedia and a reload.
const ctx = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  deviceScaleFactor: SCALE,
  reducedMotion: "reduce",
})
const page = await ctx.newPage()
for (const scheme of ["dark", "light"]) {
  await page.emulateMedia({ colorScheme: scheme })
  await page.goto(`${BASE}/dashboard`)
  await settle(page)
  for (const [name, open] of Object.entries(PAGES)) {
    await open(page)
    const file = path.join(OUT, `console-${name}-${scheme}.png`)
    await page.screenshot({ path: file })
    console.log("wrote", path.relative(process.cwd(), file))
  }
}
await browser.close()
