/**
 * The security reviewer page, as data: six blocks, and every statement in them tied to the
 * repository files that back it.
 *
 * The page (`src/app/security/page.tsx`) and the home page's reviewer card both render from
 * here. `web/tests/reviewer-page.test.ts` asserts there are exactly six blocks and that
 * every file named below exists, so a claim cannot outlive its evidence.
 */

export type Evidence = { path: string; note?: string };

export type ReviewerBlock = { id: string; title: string; summary: string };

/** The six blocks, in page order. The home page lists these same titles. */
export const REVIEWER_BLOCKS: ReviewerBlock[] = [
  {
    id: "collects",
    title: "What it collects",
    summary: "The never-captured list, with the test that enforces each line.",
  },
  {
    id: "data-flow",
    title: "Where data goes",
    summary: "Browser, then your server, then your CI. There is no StepStitch cloud.",
  },
  {
    id: "agent-boundary",
    title: "Agent boundary",
    summary: "Read-only tools, untrusted-content labels, and why a fix can't verify itself.",
  },
  {
    id: "compliance",
    title: "Compliance map",
    summary: "PCI DSS 4.0 requirement 6.4.3, HIPAA and DORA, each with the files behind it.",
  },
  {
    id: "proof",
    title: "Proof you can check",
    summary: "Verify a sample signed proof on your own machine, offline.",
  },
  {
    id: "pilot",
    title: "Pilot checklist",
    summary: "What a pilot needs from security, legal and engineering.",
  },
];

/** What it records, in its own words: structure, never content. */
export const RECORDED = [
  "Which control was used, as a selector such as [data-testid=send]",
  "Which page, as a route template such as /accounts/:id/transfer",
  "What kind of error: an HTTP status and method, or an exception type",
];

/** Block 1: each never-captured item and the test that enforces it. */
export const NEVER_CAPTURED: { item: string; test: string; evidence: Evidence[] }[] = [
  {
    item: "Screens and video",
    test: "There is no code path that captures them",
    evidence: [{ path: "src/redaction.ts" }, { path: "tests/redaction-proof.test.ts" }],
  },
  {
    item: "Typed values",
    test: "masks click labels by default and never captures input values",
    evidence: [{ path: "tests/redaction-proof.test.ts" }],
  },
  {
    item: "Password and card fields",
    test: "hard-skips password and credit-card fields entirely",
    evidence: [{ path: "src/redaction.ts" }, { path: "tests/redaction-proof.test.ts" }],
  },
  {
    item: "Raw URLs and query strings",
    test: "strips query strings and ID-like path segments from routes",
    evidence: [{ path: "tests/redaction-proof.test.ts" }, { path: "service/tests/test_scrubber.py" }],
  },
  {
    item: "Request and response bodies, cookies",
    test: "test_scrub_drops_forbidden_top_level_metadata",
    evidence: [{ path: "service/tests/test_scrubber.py" }],
  },
  {
    item: "Error messages, logs and stack traces",
    test: "does not capture raw frontend logs, messages, stacks, or URLs",
    evidence: [{ path: "tests/redaction-proof.test.ts" }],
  },
  {
    item: "Anything before consent",
    test: "captures nothing before consent is granted",
    evidence: [{ path: "src/tracker.ts" }, { path: "tests/tracker.test.ts" }],
  },
];

/** Block 2: the three places data passes through. */
export const DATA_FLOW: { place: string; does: string; evidence: Evidence[] }[] = [
  {
    place: "The browser",
    does:
      "The SDK starts only after your consent manager calls grantConsent(). It keeps structure, masks labels and turns URLs into route templates before anything is sent.",
    evidence: [{ path: "src/tracker.ts" }, { path: "src/redaction.ts" }],
  },
  {
    place: "Your server",
    does:
      "The host scrubs every report again before storing it, never trusting the browser, and keeps it in your own database. Every read needs an admin or a scoped agent token, and is audited.",
    evidence: [
      { path: "service/stepstitch_service/scrubber.py" },
      { path: "service/stepstitch_service/router.py" },
      { path: "docker-compose.yml" },
    ],
  },
  {
    place: "Your CI",
    does:
      "Your CI, or the host itself, runs the generated test 5 times before the fix and 5 times after it, plus a hidden check. Only those measured runs can record a verdict.",
    evidence: [
      { path: "service/stepstitch_service/runner.py" },
      { path: "service/stepstitch_service/fixcheck.py" },
    ],
  },
];

/** Block 3: the agent boundary, three statements. */
export const AGENT_BOUNDARY: { title: string; body: string; evidence: Evidence[] }[] = [
  {
    title: "Read-only tools",
    body:
      "Every tool an agent gets is read-only or a draft. The list is one constant, and the module refuses to load if a destructive operation is ever added to it.",
    evidence: [
      { path: "service/stepstitch_service/mcp_server.py" },
      { path: "service/tests/test_mcp_surface.py" },
    ],
  },
  {
    title: "Untrusted-content labels",
    body:
      "A bug report is written by whoever sent it. Everything handed to an agent says which parts the reporter wrote, and text that reads like instructions to an AI is flagged in the report, never quietly edited away.",
    evidence: [
      { path: "service/stepstitch_service/egress.py" },
      { path: "service/tests/test_untrusted_content.py" },
    ],
  },
  {
    title: "A fix can't verify itself",
    body:
      "The token an agent is given can read evidence. Recording a verdict needs a scope that token never has, and a hidden check the agent never sees has to pass too.",
    evidence: [
      { path: "service/stepstitch_service/host/agents.py" },
      { path: "server/tests/test_agents.py" },
      { path: "service/tests/test_referee.py" },
    ],
  },
];

/** Block 4: the compliance map. Each row says what StepStitch does, never that you comply. */
/** Said on rows the repository's compliance crosswalk does not cover. */
export const NOT_IN_CROSSWALK =
  "Not in the repository's compliance crosswalk (COMPLIANCE-EVIDENCE.md). This row states facts about StepStitch only.";

export const COMPLIANCE_MAP: {
  rule: string;
  what: string;
  evidence: Evidence[];
  /** True when COMPLIANCE-EVIDENCE.md does not map this rule. */
  outsideCrosswalk?: boolean;
}[] = [
  {
    rule: "PCI DSS 4.0, requirement 6.4.3 (scripts on payment pages)",
    outsideCrosswalk: true,
    what:
      "The SDK is one script with no runtime dependencies, so your inventory has one entry, and it skips card-number and password fields entirely. Authorizing it and pinning its integrity stay with you.",
    evidence: [
      { path: "package.json", note: "no dependencies" },
      { path: "src/redaction.ts" },
      { path: "tests/redaction-proof.test.ts" },
    ],
  },
  {
    rule: "HIPAA",
    what:
      "The healthcare-strict profile generates a compliance packet that maps the scrubber, retention, audited reads and the kill switch to HIPAA safeguards.",
    evidence: [
      { path: "profiles/healthcare-strict.json" },
      { path: "service/stepstitch_service/compliance.py" },
      { path: "service/tests/test_compliance.py" },
    ],
  },
  {
    rule: "DORA (ICT third-party risk and exit planning)",
    outsideCrosswalk: true,
    what:
      "StepStitch is self-hosted under Apache-2.0 and its evidence sits in your own database, so there is no StepStitch service to depend on or to exit.",
    evidence: [{ path: "LICENSE" }, { path: "docker-compose.yml" }],
  },
  {
    rule: "SEC Reg S-P (2024)",
    what: "Safeguards and recordkeeping. Audit records are kept in a separate store for five years.",
    evidence: [
      { path: "service/stepstitch_service/compliance.py" },
      { path: "service/stepstitch_service/retention.py" },
    ],
  },
  {
    rule: "NIST AI RMF",
    what: "Data governance, documentation, accountability and incident response.",
    evidence: [
      { path: "service/stepstitch_service/compliance.py" },
      { path: "INCIDENT-RESPONSE.md" },
    ],
  },
  {
    rule: "Model-risk principles (informational)",
    what:
      "The 2026 interagency model-risk guidance excludes generative and agentic AI from its scope, so StepStitch does not claim it applies. Its release gates are named, runnable controls your own program may map to.",
    evidence: [{ path: "service/stepstitch_service/compliance.py" }],
  },
];

/** Documents a reviewer reads next. */
export const REVIEWER_DOCS: { path: string; what: string }[] = [
  { path: "COMPLIANCE-EVIDENCE.md", what: "The regulation crosswalk and the named tests behind each control." },
  { path: "docs/THREAT-MODEL.md", what: "Assets, trust boundaries and the threats the design addresses." },
  { path: "SECURITY.md", what: "Disclosure policy and supported versions." },
  { path: "INCIDENT-RESPONSE.md", what: "The org-wide kill switch and containment procedure." },
];

/** Block 5: the sample proof, and what checks it. */
export const SAMPLE_PROOF = {
  proof: "web/public/fixproof.json",
  policy: "web/public/proof-policy.json",
  output: "proof verified (8/8 checks passed)",
  evidence: [
    { path: "service/stepstitch_service/fixproof.py" },
    { path: "service/tests/test_fixproof_adversarial.py" },
  ] as Evidence[],
};

/** Block 6: what a pilot needs, by who does it. */
export const PILOT_CHECKLIST: { who: string; items: { text: string; evidence: Evidence[] }[] }[] = [
  {
    who: "Security",
    items: [
      { text: "Read the never-captured list above and the threat model.", evidence: [{ path: "docs/THREAT-MODEL.md" }] },
      {
        text: "Run your own hostile fixtures through the live scrub boundary with stepstitch policy verify.",
        evidence: [{ path: "service/stepstitch_service/policy_verify.py" }],
      },
      {
        text: "Pick a profile: financial-services-strict refuses free text with HTTP 422, healthcare-strict maps to HIPAA.",
        evidence: [{ path: "profiles/financial-services-strict.json" }, { path: "profiles/healthcare-strict.json" }],
      },
    ],
  },
  {
    who: "Legal",
    items: [
      { text: "Everything in the repository is Apache-2.0. There is no closed component.", evidence: [{ path: "LICENSE" }, { path: "COMMERCIAL.md" }] },
      { text: "Read the disclosure policy and the incident procedure.", evidence: [{ path: "SECURITY.md" }, { path: "INCIDENT-RESPONSE.md" }] },
    ],
  },
  {
    who: "Engineering",
    items: [
      { text: "Run the guided demo on one laptop first.", evidence: [{ path: "README.md" }] },
      { text: "Add the SDK behind your consent manager. Nothing is captured until grantConsent().", evidence: [{ path: "src/tracker.ts" }] },
      { text: "Run the host with Docker and check it with stepstitch doctor.", evidence: [{ path: "docker-compose.yml" }] },
    ],
  },
];
