"use client";

import { useEffect, useState } from "react";
import { useReducedMotion } from "motion/react";
import {
  CARDS,
  CONSOLE_TITLE,
  CONSOLE_URL,
  FACTS,
  FIX,
  LIFECYCLE,
  NOTES,
  STATUS,
} from "@/lib/console-sample";
import { REFEREE_RUNS } from "@/lib/proof";

type Stage = keyof typeof STATUS;
export type Frame = {
  stage: Stage;
  /** Fill of each lifecycle bar, 0 to 100. */
  fill: [number, number, number, number];
  red: number;
  green: number;
  hidden: boolean;
};

export const DONE: Frame = {
  stage: "fixed",
  fill: [100, 100, 100, 100],
  red: REFEREE_RUNS,
  green: REFEREE_RUNS,
  hidden: true,
};
const START: Frame = { stage: "written", fill: [0, 0, 0, 0], red: 0, green: 0, hidden: false };

/** The demo, compressed: reported, written, five red runs, five green runs, hidden check. */
function timeline(): [number, Frame][] {
  const out: [number, Frame][] = [];
  let t = 160;
  let f: Frame = { ...START, fill: [100, 0, 0, 0] };
  out.push([t, f]);
  f = { ...f, fill: [100, 100, 0, 0] };
  out.push([(t += 460), f]);
  for (let i = 1; i <= REFEREE_RUNS; i++) {
    f = { ...f, red: i, fill: [100, 100, (i * 100) / REFEREE_RUNS, 0] };
    out.push([(t += 340), f]);
  }
  f = { ...f, stage: "failing" };
  out.push([(t += 240), f]);
  for (let i = 1; i <= REFEREE_RUNS; i++) {
    f = { ...f, green: i, fill: [100, 100, 100, (i * 100) / REFEREE_RUNS] };
    out.push([(t += 340), f]);
  }
  f = { ...f, stage: "fixed", hidden: true };
  out.push([(t += 280), f]);
  return out;
}

const STATUS_TONE: Record<Stage, string> = {
  written: "border-fg/20 text-muted",
  failing: "border-bad/40 bg-bad/10 text-bad",
  fixed: "border-accent/40 bg-accent/10 text-accent",
};

/**
 * The demo run as a sequence of frames. `runId` 0 is the finished page; each new value
 * plays the run once: five red runs, then five green, then the hidden check. Under reduced
 * motion it stays on the finished page. The hero shares one run between the run strip and
 * this picture, so the page has a single orchestrated motion.
 */
export function useDemoRun(runId: number): Frame {
  const reduce = useReducedMotion();
  const [frame, setFrame] = useState<Frame>(DONE);

  useEffect(() => {
    if (runId === 0) return;
    if (reduce) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setFrame(DONE);
      return;
    }
    setFrame(START);
    const timers = timeline().map(([at, next]) => setTimeout(() => setFrame(next), at));
    return () => timers.forEach(clearTimeout);
  }, [runId, reduce]);

  return frame;
}

/**
 * The console's failure page for the demo's transfer bug, drawn from its real copy and
 * tokens (see lib/console-sample.ts). Pass `frame` to drive it from a shared run, or
 * `runId` to let it play its own.
 */
export function ConsolePicture({ runId = 0, frame: shared }: { runId?: number; frame?: Frame }) {
  const own = useDemoRun(shared ? 0 : runId);
  const frame = shared ?? own;

  const reached = { written: 1, failing: 2, fixed: 3 }[frame.stage];
  const notes = [
    NOTES.reported,
    NOTES.written,
    frame.red > 0 ? `Failed ${frame.red} of ${REFEREE_RUNS}` : NOTES.failingPending,
    frame.green > 0 ? `Passed ${frame.green} of ${REFEREE_RUNS}` : NOTES.fixedPending,
  ];

  return (
    <figure
      aria-label="The StepStitch console showing the demo's transfer failure, reproduced and then fixed"
      className="relative overflow-hidden rounded-2xl border border-fg/15 bg-bg shadow-[0_40px_90px_-48px_color-mix(in_oklab,var(--accent-solid)_55%,transparent),0_2px_6px_-2px_color-mix(in_oklab,var(--fg)_10%,transparent)]"
    >
      <div className="flex items-center gap-1.5 border-b border-line bg-surface px-3.5 py-2.5">
        <i aria-hidden className="size-2.5 rounded-full bg-fg/15" />
        <i aria-hidden className="size-2.5 rounded-full bg-fg/15" />
        <i aria-hidden className="size-2.5 rounded-full bg-fg/15" />
        <span className="ml-3 truncate font-mono text-[11.5px] text-muted">{CONSOLE_URL}</span>
      </div>

      <div className="grid gap-4 p-4 sm:p-6">
        <div className="grid gap-2.5">
          <p className="text-[17px] font-semibold leading-snug tracking-[-0.02em] text-fg sm:text-[19px]">
            {CONSOLE_TITLE}
          </p>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[12px] text-muted">
            <span
              aria-live="polite"
              data-testid="console-status"
              className={`rounded-full border px-2.5 py-0.5 font-medium transition-colors duration-300 ${STATUS_TONE[frame.stage]}`}
            >
              {STATUS[frame.stage]}
            </span>
            {FACTS.map((f) => (
              <span key={f}>{f}</span>
            ))}
          </div>
        </div>

        <ol aria-label="Where this failure is" className="grid grid-cols-2 gap-x-2 gap-y-3 sm:grid-cols-4">
          {LIFECYCLE.map((label, i) => (
            <li key={label} className="relative min-w-0 pt-2.5">
              <span aria-hidden className="absolute inset-x-0 top-0 h-[3px] rounded-full bg-fg/12" />
              <span
                aria-hidden
                style={{ width: `${frame.fill[i]}%` }}
                className={`absolute left-0 top-0 h-[3px] rounded-full transition-[width] duration-500 ease-[var(--ease-spring)] motion-reduce:transition-none ${i === 2 ? "bg-bad" : "bg-accent-solid"}`}
              />
              <b className={`block text-[12.5px] font-medium ${i <= reached ? "text-fg" : "text-muted"}`}>
                {label}
              </b>
              <span className="block truncate text-[12px] text-muted">{notes[i]}</span>
            </li>
          ))}
        </ol>

        <div className="grid grid-cols-3 gap-2">
          <RunCard
            label={CARDS.before.label}
            value={frame.red > 0 ? `Failed ${frame.red} of ${REFEREE_RUNS}` : CARDS.notRunYet}
            caption={CARDS.before.caption}
            tone={frame.red > 0 ? "bad" : "idle"}
            dots={frame.red}
          />
          <RunCard
            label={CARDS.after.label}
            value={frame.green > 0 ? `Passed ${frame.green} of ${REFEREE_RUNS}` : CARDS.notRunYet}
            caption={CARDS.after.caption}
            tone={frame.green > 0 ? "ok" : "idle"}
            dots={frame.green}
          />
          <RunCard
            label={CARDS.hidden.label}
            value={frame.hidden ? CARDS.hiddenPassed : CARDS.hiddenNotRun}
            caption={CARDS.hidden.caption}
            tone={frame.hidden ? "ok" : "idle"}
          />
        </div>

        <div className="overflow-hidden rounded-xl border border-line bg-surface-2">
          <p className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 border-b border-line px-3.5 py-2 text-[11.5px] text-muted">
            <span className="font-mono text-fg">{FIX.file}</span>
            <span>{FIX.message}</span>
          </p>
          <pre className="overflow-x-auto px-3.5 py-2.5 font-mono text-[11.5px] leading-[1.7] sm:text-[12px]">
            <span className="text-muted"> {FIX.context}</span>
            {"\n"}
            <span className="text-bad">-{FIX.removed}</span>
            {"\n"}
            <span className="text-accent">+{FIX.added}</span>
          </pre>
        </div>
      </div>
    </figure>
  );
}

function RunCard({
  label,
  value,
  caption,
  tone,
  dots,
}: {
  label: string;
  value: string;
  caption: string;
  tone: "bad" | "ok" | "idle";
  dots?: number;
}) {
  const color = tone === "bad" ? "text-bad" : tone === "ok" ? "text-accent" : "text-muted";
  const dot = tone === "bad" ? "bg-bad" : "bg-accent-solid";
  return (
    <div className="flex min-w-0 flex-col rounded-xl border border-line bg-surface p-2.5 sm:p-3">
      <small className="block truncate text-[11px] text-muted sm:text-[11.5px]">{label}</small>
      <b className={`block text-[13.5px] font-semibold tabular-nums tracking-[-0.015em] sm:text-[16px] ${color}`}>
        {value}
      </b>
      {typeof dots === "number" ? (
        <span aria-hidden className="mt-1.5 flex gap-1">
          {Array.from({ length: REFEREE_RUNS }, (_, i) => (
            <i
              key={i}
              className={`size-2 rounded-[3px] transition-colors duration-200 sm:size-2.5 ${i < dots ? dot : "bg-fg/12"}`}
            />
          ))}
        </span>
      ) : null}
      <span className="mt-auto hidden pt-2 text-[11.5px] leading-snug text-muted sm:block">{caption}</span>
    </div>
  );
}
