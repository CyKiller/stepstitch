"use client";

import { useState } from "react";
import { CommandLine } from "./command-line";
import { ConsolePicture } from "./console-picture";
import { DEMO_PREREQS, DEMO_START } from "@/lib/quickstart-commands";

/**
 * The first screen: the one command to run, what it needs, and the console it opens.
 * "Watch the demo run" replays the console picture; it is the page's only motion, so
 * under reduced motion the button is hidden and the picture stays on the finished page.
 */
export function Hero() {
  const [runId, setRunId] = useState(0);

  return (
    <section id="top" className="border-b border-line">
      <div className="mx-auto grid max-w-7xl grid-cols-1 items-center gap-12 px-4 pb-14 pt-10 sm:px-6 md:pb-20 md:pt-20 lg:grid-cols-[minmax(0,0.92fr)_minmax(0,1.08fr)] lg:gap-14">
        <div>
          <h1 className="max-w-[16ch] text-balance text-[2.5rem] font-semibold leading-[1.04] tracking-[-0.035em] text-fg sm:text-5xl lg:text-[3.5rem]">
            Turn a bug report into a test that proves the fix.
          </h1>
          <p className="mt-6 max-w-[54ch] text-pretty text-[17px] leading-relaxed text-muted">
            StepStitch writes a Playwright test from what a customer did, watches it fail,
            and only calls a fix done when the same test passes. It never records screens or
            what people type.
          </p>

          <CommandLine command={DEMO_START} event="hero_copy_demo" className="mt-8 max-w-xl" />
          <p data-testid="demo-prereqs" className="mt-3 text-[13.5px] text-muted">
            A few minutes on your machine, and nothing leaves it. {DEMO_PREREQS}
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-3">
            <button
              type="button"
              onClick={() => setRunId((n) => n + 1)}
              data-analytics-event="hero_watch_demo"
              className="min-h-11 rounded-full border border-fg/20 px-5 motion-reduce:hidden text-sm font-medium text-fg transition-colors hover:border-fg/45 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              {runId === 0 ? "Watch the demo run" : "Watch it again"}
            </button>
            <a
              href="#how"
              className="text-sm font-medium text-accent underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              How it works
            </a>
          </div>
        </div>

        <ConsolePicture runId={runId} />
      </div>
    </section>
  );
}
