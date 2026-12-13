import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, render, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import PrivacyVsReplayPage from "@/app/privacy-vs-replay/page";
import {
  COMPARISON_AS_OF,
  COMPARISON_AS_OF_TEXT,
  COMPARISON_ROWS,
  COMPARISON_TOOLS,
  COMPETITOR_CLAIMS,
  NOT_STATED,
} from "@/lib/claims";

// The comparison on /privacy-vs-replay says things about other people's products, so every
// cell must be the vendor's own documented behaviour with the page that documents it, or
// say plainly that their docs do not state it. These tests hold the table to that.

const REPO = join(process.cwd(), "..");
const VENDOR_HOSTS: Record<string, string[]> = {
  jam: ["jam.dev"],
  sentry: ["docs.sentry.io", "develop.sentry.dev", "mcp.sentry.dev"],
  replayio: ["docs.replay.io"],
  momentic: ["momentic.ai"],
  posthog: ["posthog.com"],
};

afterEach(cleanup);

describe("the comparison data", () => {
  it("compares six tools on six questions, StepStitch first, as of one date", () => {
    expect(COMPARISON_TOOLS.map((t) => t.name)).toEqual([
      "StepStitch",
      "Jam",
      "Sentry (Replay + Seer)",
      "Replay.io",
      "Momentic",
      "PostHog Replay",
    ]);
    expect(COMPARISON_ROWS.map((r) => r.label)).toEqual([
      "Captures",
      "Privacy default",
      "Runnable test from a bug",
      "Proves the fix (same test fails, then passes)",
      "Self-host and license",
      "Coding-agent access",
    ]);
    expect(COMPARISON_AS_OF).toBe("2026-12-13");
    expect(COMPARISON_AS_OF_TEXT).toBe("13 December 2026");
  });

  it("sources every documented cell on that vendor's own site", () => {
    for (const row of COMPARISON_ROWS) {
      for (const [tool, cell] of Object.entries(row.others)) {
        if (cell === null) continue;
        const host = new URL(cell.source).hostname;
        expect(VENDOR_HOSTS[tool], `${tool} ${row.id}`).toContain(host);
        expect(cell.text.trim(), `${tool} ${row.id}`).toMatch(/\.["')]*$/);
      }
    }
  });

  it("registers each documented cell as a dated competitor claim, and nothing it does not state", () => {
    const documented = COMPARISON_ROWS.flatMap((r) => Object.values(r.others).filter(Boolean));
    expect(COMPETITOR_CLAIMS).toHaveLength(documented.length);
    for (const c of COMPETITOR_CLAIMS) expect(c.asOf).toBe(COMPARISON_AS_OF);
  });

  it("backs every StepStitch cell with a file in this repository", () => {
    for (const row of COMPARISON_ROWS) {
      expect(existsSync(join(REPO, row.stepstitch.evidence)), row.stepstitch.evidence).toBe(true);
    }
  });

  it("never says another tool has no bug-to-test loop: Jam and Momentic both document one", () => {
    const tests = COMPARISON_ROWS.find((r) => r.id === "runnable-test")!;
    expect(tests.others.jam?.text).toMatch(/^Yes/);
    expect(tests.others.momentic?.text).toMatch(/^Yes/);
    const page = readFileSync(join(process.cwd(), "src/app/privacy-vs-replay/page.tsx"), "utf8");
    expect(page).not.toMatch(/nobody else|no other tool|only StepStitch|unlike (?:other|every)/i);
  });
});

describe("the comparison page", () => {
  it("leads with the claim no vendor states, and dates the table", () => {
    const { container } = render(<PrivacyVsReplayPage />);
    const text = container.textContent ?? "";
    expect(text).toContain(
      "a frozen test shown to fail before the fix and pass after it, recorded as a signed proof anyone can check offline",
    );
    expect(text).toContain(`As of ${COMPARISON_AS_OF_TEXT}`);
    expect(container.querySelector(`time[datetime="${COMPARISON_AS_OF}"]`)).not.toBeNull();
  });

  it("renders every cell exactly, with its source link, in the wide table", () => {
    const { container } = render(<PrivacyVsReplayPage />);
    const table = within(container.querySelector("table")!);
    for (const t of COMPARISON_TOOLS) {
      expect(table.getByRole("columnheader", { name: t.name })).toBeTruthy();
    }
    let notStated = 0;
    for (const row of COMPARISON_ROWS) {
      const tr = container.querySelector(`tr[data-row="${row.id}"]`)!;
      expect(tr.textContent).toContain(row.stepstitch.text);
      expect(tr.querySelector(`a[data-evidence="${row.stepstitch.evidence}"]`)).not.toBeNull();
      for (const cell of Object.values(row.others)) {
        if (cell === null) {
          notStated++;
          continue;
        }
        expect(tr.textContent).toContain(cell.text);
        const link = tr.querySelector(`a[data-source="${cell.source}"]`);
        expect(link?.getAttribute("href"), cell.source).toBe(cell.source);
      }
    }
    expect(container.querySelector("table")!.querySelectorAll("[data-not-stated]")).toHaveLength(
      notStated,
    );
    expect(notStated).toBeGreaterThan(0);
    expect(table.getAllByText(NOT_STATED)).toHaveLength(notStated);
  });
});
