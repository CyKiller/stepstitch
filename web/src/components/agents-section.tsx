import { CommandLine, CopyTextButton } from "./command-line";
import { AGENT_CONNECT } from "@/lib/quickstart-commands";
import { CONSOLE_TITLE } from "@/lib/console-sample";

/** The prompt a person pastes into their agent. It names the failure and forbids editing the test. */
export const AGENT_PROMPT = `Read the StepStitch failure "${CONSOLE_TITLE}". Run its test, fix the bug, and stop when the test passes. Do not edit the test.`;

export function AgentsSection() {
  return (
    <section id="agents" className="scroll-mt-24 border-b border-line">
      <div className="mx-auto grid max-w-7xl grid-cols-1 items-start gap-10 px-4 py-20 sm:px-6 md:py-28 lg:grid-cols-2 lg:gap-14">
        <div className="max-w-xl">
          <h2 className="text-balance text-3xl font-semibold tracking-[-0.03em] text-fg md:text-[2.5rem] md:leading-[1.08]">
            Built for coding agents that can&apos;t grade their own work
          </h2>
          <p className="mt-4 text-pretty text-[17px] leading-relaxed text-muted">
            Connect Claude Code, Codex or Gemini in one command. The agent reads the failure
            and its test through read-only tools. A verdict is recorded only by your host or
            your CI, with a credential the agent never gets.
          </p>
          <a
            href="/agents"
            className="mt-6 inline-block text-sm font-medium text-accent underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            How agents connect
          </a>
        </div>

        <div className="grid min-w-0 grid-cols-1 gap-4 rounded-2xl border border-accent/30 bg-[color-mix(in_oklab,var(--accent)_5%,var(--surface))] p-5 sm:p-6">
          <CommandLine command={AGENT_CONNECT} event="agents_copy_connect" />
          <p className="rounded-xl border border-line bg-surface-2 px-4 py-3 font-mono text-[13px] leading-relaxed text-fg">
            {AGENT_PROMPT}
          </p>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
            <CopyTextButton text={AGENT_PROMPT} label="Copy this prompt for your agent" />
            <p className="text-[13.5px] text-muted">
              The token connect gives an agent can read evidence. It can never record a
              verdict.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
