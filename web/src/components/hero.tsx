"use client";

import { useState } from "react";
import { CommandLine } from "./command-line";
import { ConsolePicture, useDemoRun } from "./console-picture";
import { RedToGreen } from "./red-to-green";
import { DEMO_PREREQS, DEMO_SINCE_NOTE, DEMO_START } from "@/lib/quickstart-commands";

/**
 * The first screen, in reading order: what StepStitch does, the proof (five failing runs,
 * then five passing runs of the same test), and the one command. The console picture sits
 * beside it on wide screens. "Watch the demo run" plays one shared run through the strip
 * and the picture together; it is the page's only motion, so under reduced motion the
 * button is hidden and both stay on the finished run.
 */
export function Hero() {
  const [runId, setRunId] = useState(0);
  const frame = useDemoRun(runId);

  return (
    <section id="top" className="border-b border-line">
      <div className="mx-auto grid max-w-7xl grid-cols-1 items-start gap-12 px-4 pb-14 pt-8 sm:px-6 md:pb-20 md:pt-16 lg:grid-cols-[minmax(0,0.95fr)_minmax(0,1.05fr)] lg:gap-14">
        <div className="min-w-0">
          <h1 className="max-w-[16ch] text-balance text-[2.375rem] font-semibold leading-[1.04] tracking-[-0.035em] text-fg sm:text-5xl lg:text-[3.5rem]">
            Turn a bug report into a test that proves the fix.
          </h1>
          <p className="mt-5 max-w-[52ch] text-pretty text-[16px] leading-relaxed text-muted sm:mt-6 sm:text-[17px]">
            StepStitch writes a Playwright test from what a customer did, watches it fail,
            and only calls a fix done when the same test passes. It never records screens or
            what people type.
          </p>

          <div className="mt-7 max-w-xl sm:mt-8">
            <RedToGreen
              frame={frame}
              action={
                <button
                  type="button"
                  onClick={() => setRunId((n) => n + 1)}
                  data-analytics-event="hero_watch_demo"
                  className="min-h-11 shrink-0 rounded-full px-1 text-[13.5px] font-medium text-accent underline decoration-accent/40 underline-offset-4 transition-colors hover:decoration-accent motion-reduce:hidden focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                >
                  {runId === 0 ? "Watch the demo run" : "Watch it again"}
                </button>
              }
            />
          </div>

          <CommandLine command={DEMO_START} event="hero_copy_demo" className="mt-7 max-w-xl" />
          <p data-testid="demo-prereqs" className="mt-3 max-w-xl text-[13.5px] leading-relaxed text-muted">
            A few minutes on your machine, and nothing leaves it. {DEMO_PREREQS}{" "}
            <span data-testid="demo-since">{DEMO_SINCE_NOTE}</span>
          </p>

          <p className="mt-6 flex flex-wrap gap-x-6 gap-y-2 text-sm font-medium">
            <a
              href="#how"
              className="text-accent underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              How it works
            </a>
            <a
              href="/quickstart"
              className="text-muted underline-offset-4 hover:text-fg hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              Every way to install
            </a>
          </p>
        </div>

        <div className="min-w-0 lg:pt-3">
          <ConsolePicture frame={frame} />
        </div>
      </div>
    </section>
  );
}
