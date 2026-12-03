import { Button } from "./button";
import { REVIEWER_BLOCKS } from "@/lib/reviewer";

const points = [
  ["Self-hosted, Apache-2.0.", "Reports go to the server you run. There is no StepStitch cloud."],
  ["Scrubbed twice.", "In the browser, and again on your server before anything is stored."],
  ["Agents can't act alone.", "Every agent tool is read-only or a draft. Nothing destructive is on the list."],
  [
    "Mapped to the rules you answer to:",
    "PCI DSS 4.0 requirement 6.4.3, HIPAA and DORA, each with the file that backs it.",
  ],
];

/** The home page's pointer to /security, listing the six blocks that page answers. */
export function ReviewerCard() {
  return (
    <section id="reviewers" className="scroll-mt-24">
      <div className="mx-auto grid max-w-7xl grid-cols-1 items-start gap-10 px-4 py-20 sm:px-6 md:py-28 lg:grid-cols-2 lg:gap-14">
        <div className="grid gap-5 rounded-2xl border border-line bg-surface p-6 sm:p-8">
          <h2 className="text-balance text-[1.75rem] font-semibold leading-[1.1] tracking-[-0.03em] text-fg md:text-3xl">
            For your security reviewer
          </h2>
          <p className="text-pretty text-[16px] leading-relaxed text-muted">
            One page that answers the questions a regulated team asks before a pilot, each
            with the file or test that proves it.
          </p>
          <ul className="grid gap-2.5 pl-5 text-[15px] leading-relaxed text-muted marker:text-fg/30 [list-style:disc]">
            {points.map(([lead, rest]) => (
              <li key={lead}>
                <span className="font-medium text-fg">{lead}</span> {rest}
              </li>
            ))}
          </ul>
          <div>
            <Button href="/security" variant="secondary" event="home_reviewer_page">
              Open the reviewer page
            </Button>
          </div>
        </div>

        <ol className="grid gap-x-8 gap-y-7 sm:grid-cols-2">
          {REVIEWER_BLOCKS.map((b) => (
            <li key={b.id} className="grid gap-1.5 border-t-2 border-fg/15 pt-3">
              <a
                href={`/security#${b.id}`}
                className="w-fit text-[17px] font-semibold tracking-[-0.01em] text-fg hover:text-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              >
                {b.title}
              </a>
              <p className="text-[14.5px] leading-relaxed text-muted">{b.summary}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
