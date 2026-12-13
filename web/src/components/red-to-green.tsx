import type { ReactNode } from "react";
import { REFEREE_RUNS } from "@/lib/proof";
import { CARDS } from "@/lib/console-sample";
import type { Frame } from "./console-picture";

/**
 * The run strip: the product promise as ten marks. The demo's test runs five times while
 * the bug is there and fails every time, the fix lands, and the same test runs five more
 * times and passes every time. Counts and labels come from the same sources as the
 * console picture (REFEREE_RUNS, the console's card labels), and the marks follow the
 * hero's shared run frame, so the strip and the picture can never disagree.
 *
 * Each mark carries a shape as well as a colour (a cross or a tick), so the strip reads
 * without colour. The marks are decorative; the caption under them says the same thing
 * in words for a screen reader.
 */
export function RedToGreen({ frame, action }: { frame: Frame; action?: ReactNode }) {
  const runs = Array.from({ length: REFEREE_RUNS }, (_, i) => i);
  const before = frame.red > 0 ? `Failed ${frame.red} of ${REFEREE_RUNS}` : CARDS.notRunYet;
  const after = frame.green > 0 ? `Passed ${frame.green} of ${REFEREE_RUNS}` : CARDS.notRunYet;

  return (
    <figure data-testid="run-strip" className="grid gap-3">
      <div className="flex min-h-11 items-center justify-between gap-4">
        <p className="text-[14px] font-medium text-fg">One test, run ten times</p>
        {action}
      </div>

      <div aria-hidden className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-2 sm:gap-3">
        <div className="flex gap-1.5 sm:gap-2">
          {runs.map((i) => (
            <Mark key={i} state={i < frame.red ? "fail" : "pending"} />
          ))}
        </div>
        <span className="h-12 w-px bg-fg/25" />
        <div className="flex gap-1.5 sm:gap-2">
          {runs.map((i) => (
            <Mark key={i} state={i < frame.green ? "pass" : "pending"} />
          ))}
        </div>
      </div>

      <figcaption className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] gap-2 text-[13px] leading-snug sm:gap-3 sm:text-[13.5px]">
        <span className="grid">
          <span className="text-muted">{CARDS.before.label}</span>
          <b data-testid="strip-before" className={`font-semibold tabular-nums ${frame.red > 0 ? "text-bad" : "text-muted"}`}>
            {before}
          </b>
        </span>
        <span aria-hidden className="w-px" />
        <span className="grid">
          <span className="text-muted">{CARDS.after.label}</span>
          <b data-testid="strip-after" className={`font-semibold tabular-nums ${frame.green > 0 ? "text-accent" : "text-muted"}`}>
            {after}
          </b>
        </span>
      </figcaption>

      <p className="text-[13px] leading-relaxed text-muted">
        {frame.hidden
          ? "A hidden check no agent sees passed too, and the result is a signed proof you can check offline."
          : "Then a hidden check no agent sees, and a signed proof you can check offline."}
      </p>
    </figure>
  );
}

function Mark({ state }: { state: "fail" | "pass" | "pending" }) {
  const skin =
    state === "fail"
      ? "border-bad-solid bg-bad-solid text-white scale-100"
      : state === "pass"
        ? "border-accent-solid bg-accent-solid text-accent-fg scale-100"
        : "border-dashed border-fg/25 bg-transparent text-transparent scale-[0.88]";
  return (
    <span
      data-mark={state}
      className={`grid h-12 min-w-0 flex-1 place-items-center rounded-md border transition-[background-color,border-color,color,transform] duration-300 ease-[var(--ease-spring)] motion-reduce:transition-none ${skin}`}
    >
      <svg viewBox="0 0 16 16" className="size-3.5 sm:size-4" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round">
        {state === "pass" ? <path d="M3.5 8.5l3 3 6-7" /> : <path d="M4.5 4.5l7 7M11.5 4.5l-7 7" />}
      </svg>
    </span>
  );
}
