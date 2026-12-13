"use client";

import { useEffect, useRef, useState } from "react";

type CopyState = "idle" | "copied" | "failed";

/** What a blocked clipboard says, to the eye and to a screen reader. */
export const COPY_FAILED = "Copy failed. Select the command and copy it.";

/** Copy text to the clipboard and say what happened, in the button's own words. */
export function useCopy(text: string) {
  const [state, setState] = useState<CopyState>("idle");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("failed");
    }
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setState("idle"), 1800);
  }

  return { state, copy };
}

/**
 * A shell command with a Copy button: the one action the home page asks for. The command
 * text is selectable on its own, so a blocked clipboard still leaves a way to copy it.
 */
export function CommandLine({
  command,
  className,
  event,
}: {
  command: string;
  className?: string;
  event?: string;
}) {
  const { state, copy } = useCopy(command);

  return (
    <div
      className={`flex min-w-0 items-center justify-between gap-3 rounded-xl border border-fg/15 bg-surface py-2 pl-4 pr-2 shadow-[0_1px_0_color-mix(in_oklab,var(--fg)_4%,transparent)] sm:pl-5 ${className ?? ""}`}
    >
      <code className="min-w-0 py-1.5 font-mono text-[12.5px] text-fg min-[380px]:text-[13px] sm:overflow-x-auto sm:whitespace-nowrap sm:text-[15px]">
        <span aria-hidden className="mr-2.5 select-none text-accent">
          $
        </span>
        {/* On a phone the command wraps between words, never inside a flag. */}
        {command.split(" ").map((word, i) => (
          <span key={i}>
            {i > 0 ? " " : null}
            <span className="whitespace-nowrap">{word}</span>
          </span>
        ))}
      </code>
      <button
        type="button"
        onClick={copy}
        data-analytics-event={event}
        aria-label={
          state === "copied"
            ? "Copied"
            : state === "failed"
              ? COPY_FAILED
              : `Copy command: ${command}`
        }
        className="min-h-10 shrink-0 rounded-full bg-accent-solid px-4 text-[13px] font-semibold text-accent-fg transition-transform duration-200 ease-[var(--ease-spring)] active:scale-[0.97] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        {state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : "Copy"}
      </button>
      <span className="sr-only" aria-live="polite">
        {state === "copied" ? "Command copied" : state === "failed" ? COPY_FAILED : ""}
      </span>
    </div>
  );
}

/** A secondary copy button for longer text, such as a prompt. */
export function CopyTextButton({ text, label }: { text: string; label: string }) {
  const { state, copy } = useCopy(text);
  return (
    <button
      type="button"
      onClick={copy}
      className="min-h-10 rounded-full border border-fg/20 px-4 text-sm font-medium text-fg transition-colors hover:border-fg/40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
    >
      <span aria-live="polite">
        {state === "copied"
          ? "Copied"
          : state === "failed"
            ? "Copy failed. Select the prompt and copy it."
            : label}
      </span>
    </button>
  );
}
