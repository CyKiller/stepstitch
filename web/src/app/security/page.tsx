import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { ArrowLeft } from "@phosphor-icons/react/dist/ssr";
import { Section, SectionHeader } from "@/components/section";
import { Button } from "@/components/button";
import { CodeBlock } from "@/components/code-block";
import { Contact } from "@/components/contact";
import { GITHUB_URL, SITE_URL } from "@/lib/links";
import { claim } from "@/lib/claims";
import {
  AGENT_BOUNDARY,
  COMPLIANCE_MAP,
  DATA_FLOW,
  NEVER_CAPTURED,
  NOT_IN_CROSSWALK,
  PILOT_CHECKLIST,
  RECORDED,
  REVIEWER_BLOCKS,
  REVIEWER_DOCS,
  SAMPLE_PROOF,
  type Evidence,
} from "@/lib/reviewer";

export const metadata: Metadata = {
  title: "For your security reviewer: StepStitch",
  description:
    "What StepStitch collects and never collects, where data goes, the agent boundary, a compliance map for PCI DSS 4.0 6.4.3, HIPAA and DORA, a signed proof you can verify offline, and a pilot checklist. Each statement names the file that backs it.",
  alternates: { canonical: "/security" },
};

const VERIFY_SAMPLE = `curl -O ${SITE_URL}/fixproof.json \\
     -O ${SITE_URL}/proof-policy.json
npx stepstitch proof verify fixproof.json --policy proof-policy.json`;

function block(id: string) {
  const found = REVIEWER_BLOCKS.find((b) => b.id === id);
  if (!found) throw new Error(`unknown reviewer block: ${id}`);
  return found;
}

/** Repository files as links, so every statement carries its own evidence. */
function Files({ evidence }: { evidence: Evidence[] }) {
  return (
    <span className="flex flex-wrap gap-x-3 gap-y-1">
      {evidence.map((e) => (
        <a
          key={e.path}
          href={`${GITHUB_URL}/blob/main/${e.path}`}
          target="_blank"
          rel="noreferrer"
          data-evidence={e.path}
          className="font-mono text-[12px] text-accent underline-offset-4 [overflow-wrap:anywhere] hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        >
          {e.path}
          {e.note ? <span className="text-muted"> ({e.note})</span> : null}
        </a>
      ))}
    </span>
  );
}

function Block({ id, children }: { id: string; children: ReactNode }) {
  const b = block(id);
  return (
    <section
      id={id}
      data-reviewer-block={id}
      aria-labelledby={`${id}-title`}
      className="scroll-mt-24 border-t border-line pt-10"
    >
      <div className="grid gap-8 lg:grid-cols-[minmax(0,17rem)_minmax(0,1fr)] lg:gap-12">
        <div>
          <h2
            id={`${id}-title`}
            className="text-balance text-2xl font-semibold tracking-[-0.025em] text-fg"
          >
            {b.title}
          </h2>
          <p className="mt-2 text-[15px] leading-relaxed text-muted">{b.summary}</p>
        </div>
        <div className="min-w-0">{children}</div>
      </div>
    </section>
  );
}

export default function SecurityPage() {
  return (
    <main id="main" className="flex-1">
      <Section className="pt-12 md:pb-20">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors hover:text-fg"
        >
          <ArrowLeft size={14} weight="bold" /> Back home
        </Link>
        <div className="mt-6">
          <SectionHeader
            as="h1"
            title="For your security reviewer"
            body="The questions a regulated team asks before a pilot, answered in one page. Every statement names the file or test that backs it, in a repository you can read before anything is deployed."
          />
        </div>

        <nav aria-label="On this page" className="mt-10">
          <ol className="flex flex-wrap gap-2">
            {REVIEWER_BLOCKS.map((b) => (
              <li key={b.id}>
                <a
                  href={`#${b.id}`}
                  className="inline-flex min-h-9 items-center rounded-full border border-line bg-surface px-3.5 text-[13.5px] text-muted transition-colors hover:border-fg/30 hover:text-fg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                >
                  {b.title}
                </a>
              </li>
            ))}
          </ol>
        </nav>

        <div className="mt-14 grid gap-14">
          <Block id="collects">
            <div className="grid gap-6">
              <div className="rounded-2xl border border-line bg-surface p-5 sm:p-6">
                <h3 className="text-[15px] font-semibold text-fg">What it records</h3>
                <ul className="mt-3 grid gap-2 pl-5 text-[15px] leading-relaxed text-muted [list-style:disc] marker:text-muted">
                  {RECORDED.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
                <p className="mt-4 text-[14px] leading-relaxed text-muted">
                  The SDK masks this in the page, and the server scrubs every report again
                  before it is stored, because it never trusts the browser.
                </p>
              </div>
              <div className="overflow-hidden rounded-2xl border border-line">
                <h3 className="sr-only">Never captured, and the test that enforces it</h3>
                <table className="w-full table-fixed text-left text-[14px]">
                  <thead className="bg-surface-2 text-[12.5px] text-muted">
                    <tr>
                      <th scope="col" className="w-[36%] px-4 py-2.5 font-medium sm:w-[32%] sm:px-5">
                        Never captured
                      </th>
                      <th scope="col" className="px-4 py-2.5 font-medium sm:px-5">
                        Enforced by
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {NEVER_CAPTURED.map((n) => (
                      <tr key={n.item} className="border-t border-line bg-surface align-top">
                        <th scope="row" className="px-4 py-3.5 font-medium text-fg sm:px-5">
                          {n.item}
                        </th>
                        <td className="px-4 py-3.5 [overflow-wrap:anywhere] sm:px-5">
                          <span className="block text-muted">{n.test}</span>
                          <span className="mt-1.5 block">
                            <Files evidence={n.evidence} />
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </Block>

          <Block id="data-flow">
            <ol className="grid gap-3 lg:grid-cols-3">
              {DATA_FLOW.map((d, i) => (
                <li
                  key={d.place}
                  className="relative grid content-start gap-3 rounded-2xl border border-line bg-surface p-5"
                >
                  <div className="flex items-center gap-2.5">
                    <span
                      aria-hidden
                      className="grid size-6 place-items-center rounded-full bg-accent/12 text-[12px] font-semibold tabular-nums text-accent"
                    >
                      {i + 1}
                    </span>
                    <h3 className="text-[15px] font-semibold text-fg">{d.place}</h3>
                  </div>
                  <p className="text-[14px] leading-relaxed text-muted">{d.does}</p>
                  <Files evidence={d.evidence} />
                  {i < DATA_FLOW.length - 1 ? (
                    <span
                      aria-hidden
                      className="absolute -bottom-3 left-8 h-3 w-px bg-fg/25 lg:-right-3 lg:bottom-auto lg:left-auto lg:top-9 lg:h-px lg:w-3"
                    />
                  ) : null}
                </li>
              ))}
            </ol>
            <p className="mt-5 text-[15px] leading-relaxed text-fg">
              There is no StepStitch cloud: no account to make, and no StepStitch server
              between these three.
            </p>
          </Block>

          <Block id="agent-boundary">
            <div className="grid gap-x-8 gap-y-8 md:grid-cols-3">
              {AGENT_BOUNDARY.map((a) => (
                <div
                  key={a.title}
                  className="grid min-w-0 content-start gap-3 border-t-2 border-fg/15 pt-4"
                >
                  <h3 className="text-[15px] font-semibold text-fg">{a.title}</h3>
                  <p className="text-[14px] leading-relaxed text-muted">{a.body}</p>
                  <Files evidence={a.evidence} />
                </div>
              ))}
            </div>
            <p className="mt-5 max-w-[70ch] text-[14.5px] leading-relaxed text-muted">
              {claim("agent-cannot-self-verify")}
            </p>
          </Block>

          <Block id="compliance">
            <div className="overflow-hidden rounded-2xl border border-line">
              <h3 className="sr-only">Each rule, what StepStitch does toward it, and the files</h3>
              <dl className="divide-y divide-line bg-surface">
                {COMPLIANCE_MAP.map((c) => (
                  <div
                    key={c.rule}
                    data-compliance-rule={c.rule}
                    className="grid gap-2 px-5 py-4 md:grid-cols-[minmax(0,15rem)_minmax(0,1fr)] md:gap-6"
                  >
                    <dt className="text-[14.5px] font-semibold text-fg">{c.rule}</dt>
                    <dd className="grid gap-2">
                      <span className="text-[14px] leading-relaxed text-muted">{c.what}</span>
                      {c.outsideCrosswalk ? (
                        <span
                          data-outside-crosswalk
                          className="text-[13px] leading-relaxed text-muted"
                        >
                          {NOT_IN_CROSSWALK}
                        </span>
                      ) : null}
                      <Files evidence={c.evidence} />
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
            <p className="mt-4 text-[14px] leading-relaxed text-muted">
              {claim("controls-not-certification")}
            </p>
            <ul className="mt-6 grid gap-3 sm:grid-cols-2">
              {REVIEWER_DOCS.map((d) => (
                <li key={d.path}>
                  <a
                    href={`${GITHUB_URL}/blob/main/${d.path}`}
                    target="_blank"
                    rel="noreferrer"
                    data-evidence={d.path}
                    className="group block h-full rounded-2xl border border-line bg-surface p-4 transition-colors hover:border-accent/40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                  >
                    <span className="font-mono text-[13px] text-fg group-hover:text-accent">
                      {d.path}
                    </span>
                    <span className="mt-1 block text-[13.5px] text-muted">{d.what}</span>
                  </a>
                </li>
              ))}
            </ul>
          </Block>

          <Block id="proof">
            <div className="grid gap-4">
              <p className="max-w-[70ch] text-[15px] leading-relaxed text-muted">
                Download the sample proof and the policy it must satisfy, then check both on
                your own machine. It needs no account and no StepStitch server. Change any
                byte and run it again: it refuses the document.
              </p>
              <CodeBlock code={VERIFY_SAMPLE} />
              <p className="font-mono text-[13px] text-accent">{SAMPLE_PROOF.output}</p>
              <p className="max-w-[70ch] text-[14px] leading-relaxed text-muted">
                {claim("fixproof-signature-verified")}
              </p>
              <Files
                evidence={[{ path: SAMPLE_PROOF.proof }, { path: SAMPLE_PROOF.policy }, ...SAMPLE_PROOF.evidence]}
              />
              <div className="mt-2 flex flex-wrap gap-3">
                <Button href="/verify" trailingIcon={null} event="security_verify">
                  Verify a sample proof
                </Button>
              </div>
            </div>
          </Block>

          <Block id="pilot">
            <div className="grid gap-x-8 gap-y-8 md:grid-cols-3">
              {PILOT_CHECKLIST.map((group) => (
                <div
                  key={group.who}
                  className="grid min-w-0 content-start gap-3 border-t-2 border-fg/15 pt-4"
                >
                  <h3 className="text-[15px] font-semibold text-fg">{group.who}</h3>
                  <ul className="grid gap-4">
                    {group.items.map((item) => (
                      <li key={item.text} className="grid gap-1.5">
                        <span className="flex gap-2.5 text-[14px] leading-relaxed text-muted">
                          <span
                            aria-hidden
                            className="mt-[0.4rem] size-2.5 shrink-0 rounded-[3px] border border-fg/30"
                          />
                          {item.text}
                        </span>
                        <span className="pl-5">
                          <Files evidence={item.evidence} />
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
            <div className="mt-6 flex flex-wrap gap-3">
              <Button href="/financial-services-pilot" variant="secondary" trailingIcon={null}>
                The 30-day pilot plan
              </Button>
              <Button href="/self-host" variant="secondary" trailingIcon={null}>
                Self-host it yourself
              </Button>
            </div>
          </Block>
        </div>
      </Section>

      <div className="border-t border-line">
        <Contact />
      </div>
    </main>
  );
}
