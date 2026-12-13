import { readdirSync, readFileSync } from "node:fs";
import { join, sep } from "node:path";
import { describe, expect, it } from "vitest";

// Guard the buyer-facing copy against the one thing StepStitch must never claim: that it
// captures screens, input values, page text, the DOM, keystrokes, or raw data. Honest
// *negated* mentions ("never captures screens") are fine; an affirmative capture claim is not.
const APP = join(process.cwd(), "src", "app");
// The repo root — some claims are backed by files outside web/ (CI workflows, the
// committed evidence bundle), and a claim is only as good as the proof it names.
const REPO = join(process.cwd(), "..");
const PAGES = [
  "demo/page.tsx",
  "financial-services-pilot/page.tsx",
  "privacy-vs-replay/page.tsx",
  "agents/page.tsx",
  "quickstart/page.tsx",
  "who-its-for/page.tsx",
  "page.tsx",
  "security/page.tsx",
].map((p) => join(APP, p));

// What the home page and the reviewer page actually render: their components and the
// data modules their sentences live in. The page files alone hold almost no copy.
const SHIPPED_COPY = [
  "src/components/hero.tsx",
  "src/components/console-picture.tsx",
  "src/components/proof-strip.tsx",
  "src/components/how-steps.tsx",
  "src/components/agents-section.tsx",
  "src/components/reviewer-card.tsx",
  "src/components/red-to-green.tsx",
  "src/components/team-section.tsx",
  "src/lib/console-sample.ts",
  "src/lib/roles.ts",
  "src/lib/reviewer.ts",
  "src/lib/proof.ts",
].map((p) => join(process.cwd(), p));

// A capture verb immediately followed by a sensitive object.
const CAPTURE_RE =
  /(records?|captures?|recording|screenshots?\s+of)\s+(the\s+|your\s+|a\s+)?(screen|screens|dom|page text|input values?|keystrokes|stack traces?|raw data)/gi;
const NEGATORS = ["never", "no ", "not ", "without", "cannot", "can't", "doesn't", "don't", "isn't", "no-"];

function offendingClaims(text: string): string[] {
  const out: string[] = [];
  for (const m of text.matchAll(CAPTURE_RE)) {
    const start = m.index ?? 0;
    const before = text.slice(Math.max(0, start - 24), start).toLowerCase();
    const negated = NEGATORS.some((n) => before.includes(n));
    if (!negated) out.push(m[0]);
  }
  return out;
}

describe("buyer-facing copy never claims screen/input/raw capture", () => {
  for (const page of [...PAGES, ...SHIPPED_COPY]) {
    it(`${page.split("/src/")[1]} makes no affirmative capture claim`, () => {
      const text = readFileSync(page, "utf8");
      expect(offendingClaims(text)).toEqual([]);
    });
  }

  it("the negation-aware scanner actually catches an affirmative claim", () => {
    // Sanity check: a real lie must be flagged, and an honest negation must not be.
    expect(offendingClaims("StepStitch records the screen of every user.")).not.toEqual([]);
    expect(offendingClaims("StepStitch never records the screen.")).toEqual([]);
  });

  it("the privacy comparison states the honest claim", () => {
    const text = readFileSync(join(APP, "privacy-vs-replay/page.tsx"), "utf8");
    expect(text).toMatch(/not\s+a\s+recording/);
  });
});

// The second rule, added with the claim registry: the site may not assert an ABSOLUTE
// the code cannot demonstrate. The scrubber redacts SSNs, cards, emails, phones, dates
// and long digit runs — a customer's name or street address in free text survives all
// of them, so "no NPI" was never a provable statement. What IS provable (a 422, a
// stored row, a measured run) is what the copy is allowed to say.
const UNPROVABLE = [
  { re: /\b(no|zero)\s+NPI\b/gi, why: "the scrubber cannot prove the absence of a name" },
  { re: /\bnever\s+captures?\s+PII\b/gi, why: "free text is user-authored; say what the server does to it" },
  { re: /\bNPI-free\b/gi, why: "states an absence nothing measures" },
  { re: /\bproving\s+no\s+NPI\b/gi, why: "asserts a proof that does not exist" },
  { re: /\bguarantees?\s+(no|zero)\b/gi, why: "a guarantee is not a control" },
  // Any "no/zero <things> PII/NPI" construction, however the list is worded. The first
  // version of this scanner enumerated exact phrases and therefore missed
  // "No screens, values or PII captured" sitting on the homepage — in a file it was
  // already reading. Match the SHAPE: a negation, then PII/NPI within a short span.
  { re: /\b(no|zero)\b[^.!?]{0,60}\b(PII|NPI)\b/gi,
    why: "absence of PII/NPI in user-authored text is not demonstrable" },
];

/**
 * EVERY buyer-facing surface, discovered by walking the tree — not an enumerated list.
 *
 * The first version of this named eleven files while the site had fifty-two, and so
 * missed the footer, the Open Graph card and the site-wide meta description, all of
 * which carried "No screens, no input values, no PII". That is the same defect as
 * enumerating exact phrases instead of matching the shape, one layer up: an allowlist
 * of places rather than of words. A new page is covered the moment it is created.
 */
function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) return walk(full);
    return entry.isFile() && /\.tsx?$/.test(entry.name) ? [full] : [];
  });
}

const ALL_COPY = [
  ...walk(join(process.cwd(), "src", "app")),
  ...walk(join(process.cwd(), "src", "components")),
  // Data modules whose strings render as page copy.
  ...SHIPPED_COPY.filter((f) => f.includes(`${sep}lib${sep}`) || f.includes("/lib/")),
];

/**
 * Strip code comments before scanning. A comment explaining WHY a claim was removed
 * ("\"No PII captured\" was the claim here, and we cannot keep it") is not a claim
 * made to a visitor — it never renders. Without this, writing that explanation trips
 * the scanner, and the tempting fix is to weaken the pattern. Protocol slashes in
 * URLs are preserved.
 */
function renderedCopy(source: string): string {
  return source
    .replace(/\/\*[\s\S]*?\*\//g, " ")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");
}

describe("no absolute PII/NPI claim survives anywhere in the buyer copy", () => {
  for (const file of ALL_COPY) {
    it(`${file.split("/src/")[1]} makes no unprovable absolute claim`, () => {
      const text = renderedCopy(readFileSync(file, "utf8"));
      const found = UNPROVABLE.flatMap((rule) =>
        [...text.matchAll(rule.re)].map((m) => `${m[0]} — ${rule.why}`),
      );
      expect(found).toEqual([]);
    });
  }

  it("the scanner catches the phrasing that slipped past its first version", () => {
    // The exact string that was live on the homepage and passed the original scanner.
    const missed = "No screens, values or PII captured";
    expect(
      UNPROVABLE.flatMap((r) => [...missed.matchAll(r.re)].map((m) => m[0])).length,
    ).toBeGreaterThan(0);
    // …and the replacement wording, which stops at what is demonstrable, passes.
    const honest =
      "No screens, input values or page text; free text scrubbed server-side";
    expect(
      UNPROVABLE.flatMap((r) => [...honest.matchAll(r.re)].map((m) => m[0])),
    ).toEqual([]);
  });

  it("the absolute-claim scanner actually catches one (self-test)", () => {
    const lie = "Our pilot guarantees zero NPI and never captures PII.";
    const found = UNPROVABLE.flatMap((rule) => [...lie.matchAll(rule.re)].map((m) => m[0]));
    expect(found.length).toBeGreaterThanOrEqual(2);
    // …and an honest, measurable statement passes.
    const honest =
      "Free text is refused with HTTP 422 under the strict profile, and the server " +
      "reports exactly what it stripped.";
    expect(
      UNPROVABLE.flatMap((rule) => [...honest.matchAll(rule.re)].map((m) => m[0])),
    ).toEqual([]);
  });
});

describe("buyer copy uses direct punctuation", () => {
  for (const file of ALL_COPY) {
    it(`${file.split("/src/")[1]} avoids em and en dashes`, () => {
      expect(renderedCopy(readFileSync(file, "utf8"))).not.toMatch(/[—–]/);
    });
  }
});

describe("'live' claims are conditional, never ambient", () => {
  const COMPONENTS = join(process.cwd(), "src", "components");

  it("the home page claims nothing is live", () => {
    // The console on the home page is a picture of the demo, not a running service, so
    // none of the copy that renders there may call it live.
    // The reviewer data is excluded: "the live scrub boundary" there is the running host.
    for (const file of SHIPPED_COPY.filter((f) => !f.endsWith("reviewer.ts"))) {
      const copy = renderedCopy(readFileSync(file, "utf8")).replace(/aria-live/g, "");
      expect(copy, file).not.toMatch(/\blive\b/i);
    }
  });

  it("the demo panel discloses both provenance states", () => {
    const text = readFileSync(join(COMPONENTS, "live-demo.tsx"), "utf8");
    expect(text).toContain("Bundled synthetic sample");
    expect(text).toContain("running StepStitch service");
  });

  it("the demo page may say 'measured' only because CI actually measures it", () => {
    // This used to pin the opposite: the outcomes were declared literals, so the page
    // had to say so. They are measured now — and the word is only allowed here because
    // the workflow below re-runs the reproduction in a real browser and fails on drift.
    const text = readFileSync(join(APP, "demo/page.tsx"), "utf8");
    expect(text).toContain("measured");
    // The scenario is still synthetic; only the red-to-green transition is real.
    expect(text).toContain("synthetic");
    expect(text).not.toContain("CI reports red");

    const ci = readFileSync(join(REPO, ".github/workflows/ci.yml"), "utf8");
    expect(ci).toContain("scripts/demo_red_to_green.py --measure");
    expect(ci).toContain("git diff --exit-code demo/evidence-bundle.json");
  });

  it("the committed bundle carries the provenance of its own measurement", () => {
    const bundle = JSON.parse(
      readFileSync(join(REPO, "demo/evidence-bundle.json"), "utf8"),
    );
    const measurement = bundle.steps["7_ci_verification"].measurement;
    expect(measurement.evidence_grade).toBe("measured");
    // Red then green, stated as what the runner observed rather than as a bare boolean.
    expect(measurement.red_verdict).toBe("reproduced");
    expect(measurement.green_verdict).toBe("not_reproduced");
    expect(measurement.pre_passed).toBe(false);
    expect(measurement.post_passed).toBe(true);
  });
});

describe("the guard's coverage cannot silently shrink", () => {
  it("walks the whole buyer-facing surface, not an enumerated subset", () => {
    // The regression this encodes: 11 files were scanned while 52 existed.
    expect(ALL_COPY.length).toBeGreaterThan(40);
  });

  it("covers the three surfaces that escaped the enumerated version", () => {
    for (const rel of [
      "src/components/footer.tsx",
      "src/app/opengraph-image.tsx",
      "src/app/layout.tsx",
    ]) {
      expect(ALL_COPY.some((f) => f.endsWith(rel.replace(/\//g, sep)))).toBe(true);
    }
  });
});

describe("the site claims only artifacts that are published", () => {
  // No container image is published: the repository has a Dockerfile you build. The FAQ
  // once said the service "ships as a Docker image" and the self-host page told readers to
  // pull one from a registry. Both are claims the release process does not back.
  it("never tells a reader to pull a prebuilt image or says one ships", () => {
    for (const file of ALL_COPY) {
      const text = renderedCopy(readFileSync(file, "utf8"));
      expect(text, file).not.toMatch(/ghcr\.io|docker pull|ships as a Docker image|published (multi-arch )?image/i);
    }
  });

  it("uses plain descriptions, not sales words", () => {
    for (const file of ALL_COPY) {
      expect(readFileSync(file, "utf8"), file).not.toMatch(/\bmoats?\b/i);
    }
  });
});
