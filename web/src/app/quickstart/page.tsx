import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "@phosphor-icons/react/dist/ssr";
import { Section, SectionHeader } from "@/components/section";
import { Reveal } from "@/components/reveal";
import { Button } from "@/components/button";
import { CodeBlock } from "@/components/code-block";
import { NPM_URL } from "@/lib/links";
import {
  DEMO_PREREQS,
  DEMO_SINCE_NOTE,
  DEMO_PROOF_VERIFY,
  DEMO_START,
  DOCKER_DOCTOR,
  DOCKER_SEED,
  DOCKER_UP,
  MANUAL_HOST_TERMINAL_1,
  MANUAL_HOST_TERMINAL_2,
  OFFLINE_DEMO,
  OFFLINE_DEMO_WINDOWS_ACTIVATE,
  SDK_INSTALL,
} from "@/lib/quickstart-commands";

export const metadata: Metadata = {
  title: "Quickstart: StepStitch",
  description:
    "Four ways in: watch the guided demo fix a planted bug, add the zero-dependency SDK with npm alone, prove the whole loop offline with Node and Python, or run the full host with Docker and walk a trace to a verified red-to-green fix. Every command works in the order shown.",
};

// Each journey states its real prerequisites up front, and its commands are imported from
// one shared module so the README, this page, and the clean-install CI gate can never
// document three different sequences.
type Step = { title: string; body: string; code?: string; caption?: string };
type Journey = { name: string; short: string; prereqs: string; intro: string; steps: Step[] };

const slug = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

const journeys: Journey[] = [
  {
    name: "Watch it fix a bug, start to finish",
    short: "One command, a few minutes. Node 20+, git and uv.",
    prereqs: `${DEMO_PREREQS} ${DEMO_SINCE_NOTE} Without uv, the launcher prints the command that installs it, or add --install-uv and it installs uv for you. Nothing leaves your machine.`,
    intro:
      "One command opens the console on a separate demo store and serves a small demo bank app with one planted bug on its own loopback port (8322 by default). A guide in the console walks the loop. There are no fallbacks: without git it stops with a plain message.",
    steps: [
      {
        title: "Start the guided demo",
        body: "The console opens on its own demo store in .stepstitch/demo/, so your real local store is untouched, and a .gitignore there keeps the demo out of your commits. The first run may ask to install the test browser, about 150 MB, once. The guide then has you run the test 5 times (it fails 5 of 5), apply the fix (a real git commit in the demo repository), and verify it (5 of 5 pass, and the hidden check passes).",
        code: DEMO_START,
      },
      {
        title: "Check the signed proof offline",
        body: "The last guide step downloads the signed proof as fixproof.json. Run this in the folder where it was saved. The demo already wrote proof-policy.json in its own folder, and the guide shows this command with that folder's full path filled in. It needs no network and no account.",
        code: DEMO_PROOF_VERIFY,
      },
    ],
  },
  {
    name: "Add the SDK to your app",
    short: "npm install, nothing else.",
    prereqs: "Needs Node and npm. Nothing else.",
    intro:
      "The zero-dependency tracker goes into the app whose bugs you want reproduced. Capture is off until a user consents.",
    steps: [
      {
        title: "Install the tracker",
        body: "One package, no transitive dependencies, works from both ESM and CommonJS. Consent is off by default: until your app calls grantConsent(), nothing is observed and nothing is sent.",
        code: SDK_INSTALL,
      },
    ],
  },
  {
    name: "Prove the loop offline",
    short: "Git, Node 20+ and Python 3.10+.",
    prereqs: "Needs Git, Node 20+, and Python 3.10+. Nothing leaves your machine.",
    intro:
      "The demo imports the real service modules for scrubbing, scoring, compiling, and verdicts. Python and the service package are therefore genuine prerequisites, and installing them is part of the sequence.",
    steps: [
      {
        title: "Clone, install the service, run the demo",
        body: "Runs the real pipeline end to end (report → scrub → score → Playwright → verdict) with no database, no network and no credentials, then asserts no forbidden field or value survived the scrub. The venv keeps the service install disposable.",
        code: OFFLINE_DEMO,
        caption: `Windows (PowerShell): activate with ${OFFLINE_DEMO_WINDOWS_ACTIVATE}. Deterministic: re-running writes an identical demo/evidence-bundle.json.`,
      },
    ],
  },
  {
    name: "Run the full host",
    short: "Docker, or Python and your own Postgres.",
    prereqs:
      "Needs Docker. (Prefer no Docker? The manual path below needs Python 3.10+ and a Postgres you provide.)",
    intro:
      "One command brings up Postgres and the ingest host with throwaway dev tokens. From there you seed a trace, check the install, point reproductions at your app, and close the loop from CI.",
    steps: [
      {
        title: "Bring up Postgres and the host",
        body: "-d returns your terminal once the containers are up (follow logs with docker compose logs -f stepstitch). Then open http://localhost:8000/dashboard and paste dev-admin when the console asks for a token. These are throwaway development credentials and must never be used in production.",
        code: DOCKER_UP,
      },
      {
        title: "Seed a demo trace",
        body: "Submits one realistic, already-structural trace (transfer → 500). The script needs both variables: it refuses to guess where your host is or what its ingest token might be.",
        code: DOCKER_SEED,
      },
      {
        title: "Check the install where the configuration lives",
        body: "doctor walks the whole chain, including the environment, host, database, both tokens, capture policy, and reproduction settings, and names the fix for anything broken. It reads configuration from its own environment, so with Compose it must run inside the container; on your host shell it would truthfully report the variables missing. It never prints a secret value. (-T skips TTY allocation, so this exact line also works from scripts and CI.)",
        code: DOCKER_DOCTOR,
      },
      {
        title: "No Docker? Terminal 1: run the host",
        body: "macOS/Linux; on Windows use the Docker path above. Install the service and the host's requirements before uvicorn ever starts, and export the configuration first. STEPSTITCH_APP_BASE_URL is where generated reproductions will point: set it to your staging app now, or every repro targets localhost:3000 until you configure it. uvicorn runs in the foreground: leave this terminal open.",
        code: MANUAL_HOST_TERMINAL_1,
      },
      {
        title: "Terminal 2: check it with doctor",
        body: "A second terminal, because uvicorn owns the first. A fresh shell has neither the venv nor your exports, and doctor reads configuration only from its own environment, so activate and export again before running it.",
        code: MANUAL_HOST_TERMINAL_2,
      },
      {
        title: "Point reproductions at your app, then generate one",
        body: "A trace knows the route template, not your hostname, and never recorded what was typed. Supply the rest once and every generated test carries a READY / NEEDS-CONFIG checklist naming anything still missing. Configuration stores env var names, never credentials.",
        code: "curl -X PUT -H \"Authorization: Bearer $STEPSTITCH_ADMIN_TOKEN\" \\\n  -H 'Content-Type: application/json' \\\n  -d '{\"config\":{\"base_url\":\"https://staging.your-app.example\",\"route_params\":{\"id\":\"1001\"}}}' \\\n  http://localhost:8000/admin/config/repro\n\ncurl -H \"Authorization: Bearer $STEPSTITCH_ADMIN_TOKEN\" \\\n  http://localhost:8000/api/stepstitch/v1/session/<trace_id>/playwright",
      },
      {
        title: "Close the loop from CI",
        body: "Your CI runs the reproduction on the buggy commit and again on the fix, then posts both measured outcomes. confirmed_fixed means StepStitch actually observed the test fail and then pass: if either run does not complete, nothing is recorded. Issue CI a verify-scoped token from the console's Agents tab; it never needs your admin token.",
        code: "# the console's Setup page downloads this workflow as stepstitch-repro.yml\n# red  -> checkout the pre-fix ref, run the repro, expect FAIL\n# green -> checkout the fix,       run the repro, expect PASS\ncurl -X POST -H \"Authorization: Bearer $STEPSTITCH_VERIFY_TOKEN\" \\\n  -H 'Content-Type: application/json' \\\n  -d '{\"pre_passed\": false, \"post_passed\": true, \"fix_ref\": \"PR #482\"}' \\\n  http://localhost:8000/api/stepstitch/v1/session/<trace_id>/verify   # -> confirmed_fixed",
      },
    ],
  },
];

// Continuous step numbering across the journeys, computed statically because the
// React compiler (rightly) refuses render-time mutation.
const stepOffsets = journeys.map((_, i) =>
  journeys.slice(0, i).reduce((acc, j) => acc + j.steps.length, 0),
);

export default function QuickstartPage() {
  return (
    <main id="main" className="flex-1">
      <Section className="pt-12">
        <Reveal>
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors hover:text-fg"
          >
            <ArrowLeft size={14} weight="bold" /> Back home
          </Link>
        </Reveal>
        <div className="mt-6">
          <SectionHeader
            as="h1"
            title="Four ways in, smallest first"
            body="Watch the guided demo fix a planted bug with one command. Add the SDK to your app with npm alone. Prove the whole loop offline with Node and Python. Or run the full host and watch a submitted trace become a Playwright repro and a confirmed fix. Each path states its real prerequisites, and every command works in the order shown."
          />
        </div>

        <nav aria-label="Install paths" className="mt-10">
          <ol className="grid gap-px overflow-hidden rounded-2xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-4">
            {journeys.map((journey, i) => (
              <li key={journey.name} className="bg-surface">
                <a
                  href={`#${slug(journey.name)}`}
                  className="grid h-full gap-1 p-4 transition-colors hover:bg-surface-2 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent sm:p-5"
                >
                  <span className="font-mono text-[12px] tabular-nums text-muted">
                    {String(i + 1).padStart(2, "0")}
                  </span>
                  <span className="text-[15px] font-semibold leading-snug text-fg">{journey.name}</span>
                  <span className="text-[13px] leading-snug text-muted">{journey.short}</span>
                </a>
              </li>
            ))}
          </ol>
          <p className="mt-4 text-[13px] text-muted">
            No ServiceNow, Salesforce, GitHub, Copilot, or cloud credentials required.
          </p>
        </nav>

        <div className="mt-16 grid gap-20">
          {journeys.map((journey, journeyIndex) => (
            <section
              key={journey.name}
              id={slug(journey.name)}
              aria-labelledby={`${slug(journey.name)}-title`}
              className="min-w-0 scroll-mt-24 border-t border-fg/20 pt-8"
            >
              <div className="max-w-3xl">
                <h2
                  id={`${slug(journey.name)}-title`}
                  className="text-2xl font-semibold tracking-[-0.025em] text-fg"
                >
                  {journey.name}
                </h2>
                <p className="mt-2 text-[14px] font-medium leading-relaxed text-accent">
                  {journey.prereqs}
                </p>
                <p className="mt-3 text-[15px] leading-relaxed text-muted">{journey.intro}</p>
              </div>
              <ol className="mt-8 grid">
                {journey.steps.map((s, stepIndex) => {
                  const n = stepOffsets[journeyIndex] + stepIndex + 1;
                  return (
                    <li
                      key={s.title}
                      className="group relative grid min-w-0 grid-cols-[2rem_minmax(0,1fr)] gap-x-4 pb-10 last:pb-0 sm:gap-x-5"
                    >
                      <span
                        aria-hidden
                        className="absolute bottom-0 left-[calc(1rem-0.5px)] top-9 w-px bg-line group-last:hidden"
                      />
                      <span className="relative grid size-8 place-items-center rounded-full border border-fg/25 bg-bg font-mono text-[12.5px] tabular-nums text-fg">
                        {n}
                      </span>
                      <div className="min-w-0 pt-1">
                        <h3 className="text-[17px] font-semibold tracking-[-0.01em] text-fg">{s.title}</h3>
                        <p className="mt-2 max-w-[72ch] text-[14.5px] leading-relaxed text-muted">
                          {s.body}
                        </p>
                        {s.code ? (
                          <div className="mt-4 min-w-0">
                            <CodeBlock code={s.code} caption={s.caption} />
                          </div>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ol>
            </section>
          ))}
        </div>

        <Reveal>
          <div className="mt-10 flex flex-wrap items-center gap-3">
            <Button href="/demo" trailingIcon={null}>
              See the finished demo
            </Button>
            <Button href={NPM_URL} variant="secondary" external trailingIcon={null}>
              @stepstitch/tracker on npm
            </Button>
          </div>
        </Reveal>
      </Section>
    </main>
  );
}
