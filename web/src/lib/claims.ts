/**
 * The claim registry: every material marketing statement, mapped to the thing
 * that proves it.
 *
 * The rule this encodes: **the site may not assert an absolute the code cannot
 * demonstrate.** "No NPI captured" was such an absolute: the server-side
 * scrubber redacts SSNs, cards, emails, phone numbers, dates and long digit
 * runs, but a customer's *name* or street address in free text survives every
 * one of those patterns. The product's own vocabulary already said this
 * honestly (`customer_data_status: "not_verified"`, the from_production /
 * from_reproduction split in `agent_packet.py`); the site did not.
 *
 * Scope, stated precisely so this file does not itself overclaim: the high-risk
 * surfaces: the financial-services pilot page, the FAQ's compliance answer, and the
 * competitor comparison: import their sentences from here, so copy and evidence move
 * together. The remaining entries are an evidence index: they are checked to point at
 * files that exist, and the rendered copy is independently policed by the
 * absolute-claim scanner in `web/tests/copy-claims.test.ts`. Wiring a sentence here is
 * the stronger guarantee; the scanner is the floor under every page.
 *
 * So each claim here carries:
 *   - `text`     the exact sentence rendered on the page, imported by the page
 *                so copy and evidence cannot drift apart
 *   - `kind`     measured (a test/CI job runs it) | architectural (true by
 *                construction: the code path does not exist) | policy (a
 *                default or posture, configurable)
 *   - `evidence` a repo path a reader can open, plus the test that pins it
 *   - `asOf` / `source` required for anything said about a competitor
 *
 * `web/tests/claims-registry.test.ts` asserts every evidence path exists, and
 * `web/tests/copy-claims.test.ts` refuses absolute language on the buyer pages
 * unless it belongs to a registered `measured` or `architectural` claim.
 */

export type ClaimKind = "measured" | "architectural" | "policy";

export type Claim = {
  /** Stable id: what the tests and the page both refer to. */
  id: string;
  /** The exact sentence the page renders. */
  text: string;
  kind: ClaimKind;
  /** Where a reader verifies it. `test` is the named proof, when there is one. */
  evidence: { path: string; test?: string };
  /** Required for competitor claims: when it was checked, and against what. */
  asOf?: string;
  source?: string;
};

export const CLAIMS: Claim[] = [
  // --- What the SDK does not capture (architectural: no such code path) -------
  {
    id: "no-screen-capture",
    text:
      "StepStitch never records the screen, the session, or what anyone typed: there is no code path that captures them.",
    kind: "architectural",
    evidence: { path: "src/redaction.ts", test: "tests/redaction-proof.test.ts" },
  },
  {
    id: "no-input-values",
    text:
      "Input footsteps record that an interaction happened and nothing else; password, credit-card and [data-sensitive] fields are skipped entirely.",
    kind: "architectural",
    evidence: { path: "src/tracker.ts", test: "tests/redaction-proof.test.ts" },
  },
  {
    id: "routes-are-templates",
    text:
      "URLs are reduced to route templates (/accounts/:id) before they leave the browser, and again on the server.",
    kind: "architectural",
    evidence: { path: "src/redaction.ts", test: "service/tests/test_scrubber.py" },
  },

  // --- What the server proves (measured: a test or CI job runs it) ------------
  {
    id: "strict-schema-passed",
    text:
      "Under the financial-services-strict profile the server refuses free text, unapproved selectors and undeclared routes with HTTP 422, and stamps what survived strict_schema_passed.",
    kind: "measured",
    evidence: {
      path: "service/stepstitch_service/scrubber.py",
      test: "service/tests/test_strict_policy.py",
    },
  },
  {
    id: "hostile-post-cannot-persist",
    text:
      "A hand-rolled hostile POST cannot persist the values it carries: the server scrubs every ingestion before storage, independent of the SDK, and records what it stripped.",
    kind: "measured",
    evidence: {
      path: "service/stepstitch_service/scrubber.py",
      test: "service/tests/test_scrubber.py",
    },
  },
  {
    id: "browser-to-database-measured",
    text:
      "CI runs the whole chain with no mocks: real browser, real SDK, same-origin proxy, and real scrubber. It then reads the stored database row back and asserts no form value reached storage.",
    kind: "measured",
    evidence: {
      path: "scripts/live_financial_loop.py",
      test: ".github/workflows/ci.yml",
    },
  },
  {
    id: "red-to-green-measured",
    text:
      "confirmed_fixed is derived from two measured runs: the same frozen test failing before the fix and passing after, never from a caller asserting it.",
    kind: "measured",
    evidence: {
      path: "service/stepstitch_service/verification/verdict.py",
      test: "service/tests/test_verdict.py",
    },
  },
  {
    id: "tenant-fixtures-verifiable",
    text:
      "stepstitch policy verify runs your own hostile fixtures through the live scrub boundary and reports, per fixture, whether it was rejected, dropped or redacted.",
    kind: "measured",
    evidence: {
      path: "service/stepstitch_service/policy_verify.py",
      test: "service/tests/test_policy_verify.py",
    },
  },

  // --- What StepStitch does NOT claim (the honest limit) ----------------------
  {
    id: "reproduction-not-certified",
    text:
      "Evidence from a local reproduction is scrubbed and never comes from the reported session, but the application under test is yours. StepStitch therefore marks that data customer_data_status: not_verified rather than certifying it.",
    kind: "architectural",
    evidence: {
      path: "service/stepstitch_service/agent_packet.py",
      test: "service/tests/test_agent_packet.py",
    },
  },
  {
    id: "controls-not-certification",
    text:
      "StepStitch provides technical controls and evidence, not a compliance certification.",
    kind: "policy",
    evidence: { path: "COMPLIANCE-EVIDENCE.md", test: "service/tests/test_compliance.py" },
  },

  // --- Independent verification (the second pillar) ---------------------------
  {
    id: "attestation-self-verifiable",
    text:
      "The attestation is canonical JSON hashed with SHA-256 and signed with a key only your tenant holds: anyone can recompute the hash or run cosign verify-blob without asking us anything.",
    kind: "measured",
    evidence: {
      path: "service/stepstitch_service/attestation.py",
      test: "service/tests/test_attestation.py",
    },
  },
  {
    id: "agent-cannot-self-verify",
    text:
      "The credential handed to a coding agent cannot write a verdict: the verify scope sits outside the agent scope ladder, so the token that proposes a fix can never be the token that records it worked.",
    kind: "architectural",
    evidence: {
      path: "service/stepstitch_service/host/agents.py",
      test: "server/tests/test_agents.py",
    },
  },
  {
    id: "evidence-grade-uncounterfeitable",
    text:
      "Evidence grades are derived from how an outcome was obtained, never accepted from a caller: a payload claiming a signed grade is recorded as asserted.",
    kind: "measured",
    evidence: {
      path: "service/stepstitch_service/evidence.py",
      test: "service/tests/test_evidence.py",
    },
  },
  {
    id: "fixproof-offline-verifiable",
    text:
      "A FixProof is an in-toto statement whose hash is reproducible from the document alone: stepstitch proof verify checks it offline against your policy, with no host, no account, and no trust in whoever handed it over.",
    kind: "measured",
    evidence: {
      path: "service/stepstitch_service/fixproof.py",
      test: "service/tests/test_proof_cli.py",
    },
  },
  {
    id: "fixproof-mutation-covered",
    text:
      "Every leaf of the proof statement is mutation-tested: altering, deleting, or inserting any field makes offline verification refuse the document, and the mutation surface is enumerated from the statement itself so it cannot silently shrink.",
    kind: "measured",
    evidence: {
      path: "service/stepstitch_service/fixproof.py",
      test: "service/tests/test_fixproof.py",
    },
  },
  {
    id: "fixproof-no-raw-values",
    text:
      "The proof binds digests, statuses, and identities: a proof built from a hostile ingest is scanned against the canary values and none of them appear in the exported document.",
    kind: "measured",
    evidence: {
      path: "service/stepstitch_service/fixproof.py",
      test: "service/tests/test_fixproof.py",
    },
  },
  {
    id: "fixproof-signature-verified",
    text:
      "The signature check is cryptographic, not cosmetic. An Ed25519 signature is verified against keys your policy names; a fabricated document with a recomputed hash, a fake signature string, and a valid signature by an untrusted key are each refused, and each refusal is a permanent test.",
    kind: "measured",
    evidence: {
      path: "service/stepstitch_service/fixproof.py",
      test: "service/tests/test_fixproof_adversarial.py",
    },
  },

  // --- Posture defaults (policy: configurable, but this is the default) -------
  {
    id: "consent-gated",
    text:
      "Capture is off until your consent manager calls grantConsent(), and it honors Global Privacy Control and Do-Not-Track.",
    kind: "policy",
    evidence: { path: "src/tracker.ts", test: "tests/tracker.test.ts" },
  },
  {
    id: "self-hosted",
    text:
      "Self-hosted and Apache-2.0: the evidence stays inside your boundary and every line is auditable.",
    kind: "policy",
    evidence: { path: "LICENSE" },
  },
];

const BY_ID = new Map(CLAIMS.map((c) => [c.id, c]));

/** The exact registered sentence. Throws on an unknown id so a typo fails the build. */
export function claim(id: string): string {
  const found = BY_ID.get(id);
  if (!found) throw new Error(`unknown claim id: ${id}`);
  return found.text;
}

export function getClaim(id: string): Claim {
  const found = BY_ID.get(id);
  if (!found) throw new Error(`unknown claim id: ${id}`);
  return found;
}

/**
 * The comparison on /privacy-vs-replay: six tools, six questions, as of one date.
 *
 * A statement about someone else's product must say when it was checked and against
 * what, or it is an assertion that ages badly. So every competitor cell is either the
 * vendor's own documented behaviour with the page that says it, or `null`, which renders
 * as "Not stated in their docs". Nothing is inferred from silence. StepStitch's own cells
 * name the repository file that backs them instead of a URL.
 *
 * The copy rule: describe what each tool documents. Never claim another tool lacks a
 * bug-to-test loop (Jam and Momentic both have one). The claim StepStitch leads with is
 * the one no vendor states: a frozen test shown to fail before the fix and pass after it,
 * recorded as a signed proof anyone can check offline.
 */
export const COMPARISON_AS_OF = "2026-12-13";
export const COMPARISON_AS_OF_TEXT = "13 December 2026";
export const NOT_STATED = "Not stated in their docs";

export type ComparisonTool = "stepstitch" | "jam" | "sentry" | "replayio" | "momentic" | "posthog";

export const COMPARISON_TOOLS: { id: ComparisonTool; name: string }[] = [
  { id: "stepstitch", name: "StepStitch" },
  { id: "jam", name: "Jam" },
  { id: "sentry", name: "Sentry (Replay + Seer)" },
  { id: "replayio", name: "Replay.io" },
  { id: "momentic", name: "Momentic" },
  { id: "posthog", name: "PostHog Replay" },
];

/** A documented statement and where it is documented. `null` means not stated. */
export type ComparisonCell = { text: string; source: string } | null;

export type ComparisonRow = {
  id: string;
  label: string;
  /** StepStitch's own answer, backed by a repository file. */
  stepstitch: { text: string; evidence: string };
  others: Record<Exclude<ComparisonTool, "stepstitch">, ComparisonCell>;
};

export const COMPARISON_ROWS: ComparisonRow[] = [
  {
    id: "captures",
    label: "Captures",
    stepstitch: {
      text: "Structure only (which control, which page), never typed values, page text, screens, cookies or bodies.",
      evidence: "src/redaction.ts",
    },
    others: {
      jam: {
        text: "Video, screenshots, console, network, errors, clicks and typed input, device info.",
        source: "https://jam.dev/docs",
      },
      sentry: {
        text: "DOM replay, clicks, navigations, network, console, errors.",
        source: "https://docs.sentry.io/product/explore/session-replay/",
      },
      replayio: {
        text: "Full runtime recording with time travel: console, network, interactions, React state.",
        source: "https://docs.replay.io/",
      },
      momentic: {
        text: "Its AI agent's (Mo) findings: expected vs actual, repro steps, screenshots.",
        source: "https://momentic.ai/docs/mo.md",
      },
      posthog: {
        text: "DOM, clicks, scrolls; console and network on for new projects, headers and bodies only if you turn them on.",
        source: "https://posthog.com/docs/session-replay",
      },
    },
  },
  {
    id: "privacy-default",
    label: "Privacy default",
    stepstitch: { text: "Off until consent; text masked unless an element opts in; inputs never read.", evidence: "src/tracker.ts" },
    others: {
      jam: {
        text: 'Blurs detected sensitive fields by default in the Jam.js snippet and Recording Links ("Blurring is enabled by default once the snippet is installed.").',
        source: "https://jam.dev/docs/auto-blur",
      },
      sentry: {
        text: "Masks all text and inputs, blocks media by default.",
        source: "https://docs.sentry.io/platforms/javascript/session-replay/privacy/",
      },
      replayio: {
        text: 'Masking not stated; recordings "Private by default" (access).',
        source: "https://docs.replay.io/reference/security-and-privacy/privacy-principles",
      },
      momentic: null,
      posthog: {
        text: 'Inputs masked, "General text is not masked by default."',
        source: "https://posthog.com/docs/session-replay/privacy",
      },
    },
  },
  {
    id: "runnable-test",
    label: "Runnable test from a bug",
    stepstitch: {
      text: "Yes, Playwright, from the user's report.",
      evidence: "service/stepstitch_service/compiler.py",
    },
    others: {
      jam: {
        text: "Yes, written by your coding agent through its jam-to-e2e skill, in your repo's test runner.",
        source: "https://jam.dev/docs/turn-a-jam-into-a-test.md",
      },
      sentry: {
        text: "Only on request, by asking Autofix for a regression test.",
        source: "https://docs.sentry.io/product/ai-in-sentry/seer/autofix/",
      },
      replayio: null,
      momentic: {
        text: "Yes, Momentic YAML (not Playwright), from a Mo session rather than a user report.",
        source: "https://momentic.ai/docs/mo/regression-tests.md",
      },
      posthog: null,
    },
  },
  {
    id: "proves-fix",
    label: "Proves the fix (same test fails, then passes)",
    stepstitch: {
      text: "Yes. Fails 5 of 5 before the fix and passes 5 of 5 after, plus a hidden check, recorded as a signed proof.",
      evidence: "service/stepstitch_service/fixproof.py",
    },
    others: {
      jam: {
        text: "The test is meant to fail until fixed, then pass; no recorded check is stated.",
        source: "https://jam.dev/docs/turn-a-jam-into-a-test.md",
      },
      sentry: null,
      replayio: {
        text: "Partly; re-runs the affected journey after a fix, no failing run before is stated.",
        source: "https://docs.replay.io/basics/replay-qa/agent-integration",
      },
      momentic: {
        text: "Fails at the bug until fixed; a pass afterwards is not stated.",
        source: "https://momentic.ai/docs/mo/regression-tests.md",
      },
      posthog: {
        text: "Not stated; its MCP can read sessions to confirm a fix.",
        source: "https://posthog.com/docs/model-context-protocol",
      },
    },
  },
  {
    id: "self-host",
    label: "Self-host and license",
    stepstitch: { text: "Yes, Apache-2.0.", evidence: "LICENSE" },
    others: {
      jam: null,
      sentry: {
        text: "Yes, under FSL (not OSI open source); Seer is not self-hostable.",
        source: "https://develop.sentry.dev/self-hosted/",
      },
      replayio: {
        text: "Not stated; enterprise customers can bring their own storage bucket.",
        source: "https://docs.replay.io/reference/security-and-privacy/security-practices",
      },
      momentic: {
        text: "Only the result viewer.",
        source: "https://momentic.ai/docs/guides/reporting/self-hosted-result-viewer",
      },
      posthog: {
        text: "Hobby Docker deploy under MIT, officially unsupported.",
        source: "https://posthog.com/docs/self-host",
      },
    },
  },
  {
    id: "agent-access",
    label: "Coding-agent access",
    stepstitch: {
      text: "MCP server, read-only and draft operations; an agent can't grade its own fix.",
      evidence: "service/stepstitch_service/mcp_server.py",
    },
    others: {
      jam: { text: "Jam MCP and CLI.", source: "https://jam.dev/docs/jam-mcp.md" },
      sentry: { text: "Hosted MCP or a local server.", source: "https://mcp.sentry.dev/" },
      replayio: {
        text: "Replay MCP and Replay QA MCP.",
        source: "https://docs.replay.io/basics/replay-qa/agent-integration",
      },
      momentic: {
        text: "Local and hosted MCP.",
        source: "https://momentic.ai/docs/coding-agents/mcp-server",
      },
      posthog: {
        text: "Hosted MCP that includes replays.",
        source: "https://posthog.com/docs/model-context-protocol",
      },
    },
  },
];

/**
 * Every statement the comparison makes about another product, flattened: one dated,
 * sourced claim per documented cell. Cells the vendor's docs do not state are not claims,
 * so they are not listed.
 */
export type CompetitorClaim = {
  id: string;
  subject: string;
  text: string;
  asOf: string;
  source: string;
};

export const COMPETITOR_CLAIMS: CompetitorClaim[] = COMPARISON_ROWS.flatMap((row) =>
  COMPARISON_TOOLS.filter((t) => t.id !== "stepstitch").flatMap((tool) => {
    const cell = row.others[tool.id as Exclude<ComparisonTool, "stepstitch">];
    return cell
      ? [
          {
            id: `${tool.id}-${row.id}`,
            subject: `${tool.name}: ${row.label}`,
            text: cell.text,
            asOf: COMPARISON_AS_OF,
            source: cell.source,
          },
        ]
      : [];
  }),
);

export const COMPETITOR_CLAIMS_AS_OF = COMPARISON_AS_OF;
