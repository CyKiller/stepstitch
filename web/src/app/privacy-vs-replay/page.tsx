import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "@phosphor-icons/react/dist/ssr";
import { Section, SectionHeader } from "@/components/section";
import { Button } from "@/components/button";
import { ComparisonTable } from "@/components/comparison-table";
import { COMPARISON_AS_OF_TEXT } from "@/lib/claims";
import { GITHUB_URL } from "@/lib/links";

export const metadata: Metadata = {
  title: "StepStitch compared with Jam, Sentry, Replay.io, Momentic and PostHog Replay",
  description: `How StepStitch compares on capture, privacy defaults, tests from bugs, proving a fix, self-hosting and agent access, from each vendor's own documentation as of ${COMPARISON_AS_OF_TEXT}. Every cell links its source.`,
  alternates: { canonical: "/privacy-vs-replay" },
  openGraph: {
    title: "StepStitch compared, cell by cell, with sources",
    description: `Capture, privacy defaults, tests from bugs and proof of a fix, from each vendor's own documentation as of ${COMPARISON_AS_OF_TEXT}.`,
    url: "/privacy-vs-replay",
  },
};

const link =
  "text-accent underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

export default function PrivacyVsReplayPage() {
  return (
    <main id="main" className="flex-1">
      <Section className="pt-12">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors hover:text-fg"
        >
          <ArrowLeft size={14} weight="bold" /> Back home
        </Link>
        <div className="mt-6">
          <SectionHeader
            as="h1"
            title="How StepStitch compares, from each vendor's own docs"
            body="Several tools now turn a bug into a test. The step StepStitch is built around is one none of the vendors below state: a frozen test shown to fail before the fix and pass after it, recorded as a signed proof anyone can check offline."
          />
        </div>

        <div className="mt-12">
          <ComparisonTable />
        </div>

        <div className="mt-8 grid gap-4 text-[14px] leading-relaxed text-muted lg:grid-cols-2 lg:gap-12">
          <p>
            Each cell says what that vendor documents, and links the page that says it.
            &ldquo;Not stated in their docs&rdquo; means we found no statement either way.
            It does not mean the tool cannot do it.
          </p>
          <p>
            Docs change. If a cell is out of date,{" "}
            <a href={`${GITHUB_URL}/issues`} target="_blank" rel="noreferrer" className={link}>
              open an issue
            </a>{" "}
            with the page that says otherwise and we will correct it.
          </p>
        </div>

        <div className="mt-14 max-w-3xl border-t border-line pt-10">
          <h2 className="text-2xl font-semibold tracking-[-0.025em] text-fg">
            What StepStitch is, in one sentence
          </h2>
          <p className="mt-4 text-[16px] leading-relaxed text-muted">
            <span className="text-fg">
              StepStitch is privacy-minimized by design and produces a regression test, not a
              recording.
            </span>{" "}
            It never captures screens, input values, page text, raw URLs, request or response
            bodies, cookies, headers, screenshots, raw console logs, or raw stack traces, so
            there is no recording to govern in the first place.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Button href="/quickstart">Run the demo</Button>
            <Button href="/security" variant="secondary">
              Read the privacy boundary
            </Button>
          </div>
        </div>
      </Section>
    </main>
  );
}
