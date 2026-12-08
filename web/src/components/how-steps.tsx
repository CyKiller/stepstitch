import type { ReactNode } from "react";
import { REFEREE_RUNS } from "@/lib/proof";
import { SAMPLE_PROOF } from "@/lib/reviewer";

// Each artifact is real output, trimmed to the lines that matter: the spec lines are what
// compiler.py writes for the demo's seeded report, the hidden check is its held-out oracle,
// and the last line is what `stepstitch proof verify` prints for the sample proof.
const SPEC = `await page.goto('http://127.0.0.1:8322/accounts/1001/transfer');
await setField(page.locator('[data-testid=amount]'), '25.005');
await page.locator('[data-testid=send]').click();
const res0 = await response0;
expect(res0.status(), 'no server error from /api/accounts/:id/transfer')
  .toBeLessThan(500);`;

const HIDDEN = `// HELD-OUT ORACLE: the flow as a whole,
// not only the reported failure.
page.on('response', (r) => {
  if (r.status() >= 500) heldOutServerErrors.push(r.status());
});`;

const NEVER = ["screens", "typed values", "page text", "raw URLs"];

const steps: { title: string; body: string; artifact: ReactNode }[] = [
  {
    title: "Capture the steps, not the person",
    body: "The SDK notes which control, which page and what kind of error. Never the screen, what was typed or the words on it.",
    artifact: (
      <ul aria-label="Never captured" className="flex flex-wrap gap-1.5">
        {NEVER.map((n) => (
          <li
            key={n}
            className="rounded-md border border-dashed border-fg/25 px-2 py-0.5 text-[12.5px] text-muted line-through decoration-bad/60"
          >
            {n}
          </li>
        ))}
      </ul>
    ),
  },
  {
    title: "Get a test that fails the same way",
    body: `StepStitch writes a Playwright test from those steps and runs it ${REFEREE_RUNS} times in a real browser. Every run has to fail.`,
    artifact: (
      <div className="grid min-w-0 gap-2">
        <Code label="From the demo's test">{SPEC}</Code>
        <p className="text-[13px] leading-relaxed text-muted">
          25.005 is a test value the demo sets in its own settings. What the customer typed
          was never captured.
        </p>
      </div>
    ),
  },
  {
    title: "Hand it to a developer or an agent",
    body: "They get the test and the evidence. A hidden check they never see runs too, so a fix can't just bend the visible test.",
    artifact: <Code label="Part of the hidden check">{HIDDEN}</Code>,
  },
  {
    title: "Keep a signed proof",
    body: "The same test, byte for byte, passes after the fix. The proof is signed, and your reviewer can verify it offline.",
    artifact: (
      <Code label="Checking the sample proof">
        <span className="text-muted">$ </span>
        {"npx stepstitch proof verify fixproof.json \\\n    --policy proof-policy.json\n"}
        <span className="text-accent">{SAMPLE_PROOF.output}</span>
      </Code>
    ),
  },
];

function Code({ label, children }: { label: string; children: ReactNode }) {
  return (
    <pre
      aria-label={label}
      className="overflow-x-auto rounded-xl border border-line bg-surface-2 px-3.5 py-3 font-mono text-[11.5px] leading-[1.7] text-fg"
    >
      <code>{children}</code>
    </pre>
  );
}

/** The four steps the guided demo walks through, each with something you can check. */
export function HowSteps() {
  return (
    <section id="how" className="scroll-mt-24 border-b border-line">
      <div className="mx-auto max-w-7xl px-4 py-20 sm:px-6 md:py-28">
        <div className="max-w-2xl">
          <h2 className="text-balance text-3xl font-semibold tracking-[-0.03em] text-fg md:text-[2.5rem] md:leading-[1.08]">
            From a customer&apos;s bug to a proven fix
          </h2>
          <p className="mt-4 text-pretty text-[17px] leading-relaxed text-muted">
            The same four steps the demo walks you through. Each one leaves something you can
            check.
          </p>
        </div>
        <ol className="mt-12 grid grid-cols-1 gap-4 md:grid-cols-2">
          {steps.map((s, i) => (
            <li
              key={s.title}
              className="grid min-w-0 grid-cols-1 content-start gap-4 rounded-2xl border border-line bg-surface p-5 sm:p-6"
            >
              <div className="flex items-start gap-3">
                <span
                  aria-hidden
                  className="mt-px grid size-7 shrink-0 place-items-center rounded-full border border-fg/20 text-[12.5px] font-medium tabular-nums text-muted"
                >
                  {i + 1}
                </span>
                <h3 className="text-lg font-semibold tracking-[-0.015em] text-fg">{s.title}</h3>
              </div>
              <p className="max-w-[56ch] text-[15px] leading-relaxed text-muted">{s.body}</p>
              {s.artifact}
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
