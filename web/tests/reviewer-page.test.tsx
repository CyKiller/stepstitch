import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import SecurityPage from "@/app/security/page";
import {
  AGENT_BOUNDARY,
  COMPLIANCE_MAP,
  DATA_FLOW,
  NEVER_CAPTURED,
  NOT_IN_CROSSWALK,
  PILOT_CHECKLIST,
  REVIEWER_BLOCKS,
  REVIEWER_DOCS,
  SAMPLE_PROOF,
} from "@/lib/reviewer";

// The reviewer page is what a security team reads before a pilot. Its value is that every
// statement names a file a reader can open, so this suite checks the files exist: a page
// that cites a deleted test is worse than one that cites nothing.

const REPO = join(process.cwd(), "..");

beforeAll(() => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }));
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
      takeRecords() {
        return [];
      }
    },
  );
});

afterEach(cleanup);

const ALL_CITED = [
  ...NEVER_CAPTURED.flatMap((n) => n.evidence),
  ...DATA_FLOW.flatMap((d) => d.evidence),
  ...AGENT_BOUNDARY.flatMap((a) => a.evidence),
  ...COMPLIANCE_MAP.flatMap((c) => c.evidence),
  ...SAMPLE_PROOF.evidence,
  { path: SAMPLE_PROOF.proof },
  { path: SAMPLE_PROOF.policy },
  ...PILOT_CHECKLIST.flatMap((g) => g.items.flatMap((i) => i.evidence)),
  ...REVIEWER_DOCS.map((d) => ({ path: d.path })),
].map((e) => e.path);

describe("the security reviewer page", () => {
  it("has exactly the six blocks, in order", () => {
    expect(REVIEWER_BLOCKS.map((b) => b.title)).toEqual([
      "What it collects",
      "Where data goes",
      "Agent boundary",
      "Compliance map",
      "Proof you can check",
      "Pilot checklist",
    ]);
    const { container } = render(<SecurityPage />);
    const rendered = [...container.querySelectorAll("[data-reviewer-block]")].map((el) => el.id);
    expect(rendered).toEqual(REVIEWER_BLOCKS.map((b) => b.id));
    for (const b of REVIEWER_BLOCKS) {
      expect(screen.getByRole("heading", { level: 2, name: b.title })).toBeTruthy();
    }
  });

  it.each([...new Set(ALL_CITED)])("cites %s, which exists in the repository", (path) => {
    expect(existsSync(join(REPO, path)), path).toBe(true);
  });

  it("renders a link for every cited file, and every rendered link is to a file that exists", () => {
    const { container } = render(<SecurityPage />);
    const linked = [...container.querySelectorAll("[data-evidence]")].map(
      (el) => el.getAttribute("data-evidence")!,
    );
    expect(new Set(linked)).toEqual(new Set(ALL_CITED));
    for (const path of linked) expect(existsSync(join(REPO, path)), path).toBe(true);
  });

  it("maps PCI DSS 4.0 requirement 6.4.3, HIPAA and DORA, each with at least one file", () => {
    for (const rule of ["PCI DSS 4.0, requirement 6.4.3", "HIPAA", "DORA"]) {
      const row = COMPLIANCE_MAP.find((c) => c.rule.startsWith(rule));
      expect(row, rule).toBeDefined();
      expect(row!.evidence.length, rule).toBeGreaterThan(0);
    }
  });

  it("says which rows the compliance crosswalk does not cover, and that stays true", () => {
    const crosswalk = readFileSync(join(REPO, "COMPLIANCE-EVIDENCE.md"), "utf8");
    const outside = COMPLIANCE_MAP.filter((c) => c.outsideCrosswalk).map((c) => c.rule);
    expect(outside.some((r) => r.startsWith("DORA"))).toBe(true);
    expect(outside.some((r) => r.startsWith("PCI DSS"))).toBe(true);
    // The note is only honest while the crosswalk really leaves these out.
    expect(crosswalk).not.toMatch(/\bDORA\b/);
    expect(crosswalk).not.toContain("6.4.3");
    const { container } = render(<SecurityPage />);
    const notes = container.querySelectorAll("[data-outside-crosswalk]");
    expect(notes).toHaveLength(outside.length);
    for (const n of notes) expect(n.textContent).toBe(NOT_IN_CROSSWALK);
  });

  it("gives the section chips and every file link a visible keyboard focus", () => {
    const { container } = render(<SecurityPage />);
    const links = [
      ...container.querySelectorAll('nav[aria-label="On this page"] a'),
      ...container.querySelectorAll("[data-evidence]"),
    ];
    expect(links.length).toBeGreaterThan(20);
    for (const a of links) expect(a.className).toContain("focus-visible:outline-2");
  });

  it("ties every never-captured item to an enforcing test file", () => {
    for (const n of NEVER_CAPTURED) {
      expect(
        n.evidence.some((e) => /(^|\/)tests?\//.test(e.path)),
        `${n.item} names no test`,
      ).toBe(true);
    }
  });

  it("states there is no StepStitch cloud, and links the sample proof to /verify", () => {
    render(<SecurityPage />);
    expect(
      screen.getByText(/There is no StepStitch cloud: no account to make/).tagName,
    ).toBe("P");
    expect(
      screen.getByRole("link", { name: "Verify a sample proof" }).getAttribute("href"),
    ).toBe("/verify");
    expect(existsSync(join(REPO, "web/src/app/verify/page.tsx"))).toBe(true);
  });

  it("keeps the contact form that other pages link to as /security#contact", () => {
    const { container } = render(<SecurityPage />);
    expect(container.querySelector("#contact")).not.toBeNull();
  });
});
