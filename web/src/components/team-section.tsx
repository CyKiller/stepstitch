import { BYO_ROUTES, ROLE_PAGES } from "@/lib/roles";
import {
  API_REFERENCE_URL,
  BYO_CONSOLE_URL,
  HEADLESS_EXAMPLE_URL,
  OPENAPI_URL,
} from "@/lib/links";

const link =
  "text-accent underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

const BYO_LINKS = [
  { href: BYO_CONSOLE_URL, label: "Build your own console" },
  { href: API_REFERENCE_URL, label: "API reference" },
  { href: OPENAPI_URL, label: "OpenAPI file" },
  { href: HEADLESS_EXAMPLE_URL, label: "Example: a console with no build step" },
];

/**
 * The rest of the team: three role pages in the console, and the API for teams that
 * would rather build their own front end. One section, so the home page stays short.
 */
export function TeamSection() {
  return (
    <section id="teams" aria-labelledby="teams-title" className="scroll-mt-24 border-b border-line">
      <div className="mx-auto max-w-7xl px-4 py-20 sm:px-6 md:py-28">
        <div className="grid grid-cols-1 gap-10 lg:grid-cols-[minmax(0,24rem)_minmax(0,1fr)] lg:gap-16">
          <div>
            <h2
              id="teams-title"
              className="text-balance text-3xl font-semibold tracking-[-0.03em] text-fg md:text-[2.5rem] md:leading-[1.08]"
            >
              A page for each team
            </h2>
            <p className="mt-4 text-pretty text-[17px] leading-relaxed text-muted">
              Engineering works the failure queue. Support, Security and Leadership each
              open the same console, on the same host, at a page that answers their own
              question. A role picks the front page, not what anyone can see.
            </p>
          </div>

          <ol className="grid">
            {ROLE_PAGES.map((r) => (
              <li
                key={r.role}
                data-testid="role-page"
                className="grid gap-2 border-t border-line py-6 first:border-t-0 first:pt-0 sm:grid-cols-[7.5rem_minmax(0,1fr)] sm:gap-6 lg:first:border-t lg:first:pt-6"
              >
                <p className="pt-1 text-[13.5px] font-medium text-muted">{r.role}</p>
                <div className="grid gap-1.5">
                  <h3 className="text-pretty text-[1.3rem] font-semibold leading-snug tracking-[-0.02em] text-fg">
                    {r.title}
                  </h3>
                  <p className="max-w-[60ch] text-[15px] leading-relaxed text-muted">{r.summary}</p>
                </div>
              </li>
            ))}
          </ol>
        </div>

        <div
          id="own-ui"
          className="mt-14 grid grid-cols-1 gap-8 border-t border-line pt-12 lg:grid-cols-[minmax(0,24rem)_minmax(0,1fr)] lg:gap-16"
        >
          <div>
            <h2 className="text-balance text-2xl font-semibold tracking-[-0.025em] text-fg">
              Or bring your own UI
            </h2>
            <p className="mt-3 text-pretty text-[15.5px] leading-relaxed text-muted">
              The console is one front end over a public HTTP API. A wall display, a page in
              your portal or a chat bot can read the same events, statuses, links and audit
              log, with the smallest token that works.
            </p>
            <ul className="mt-5 grid gap-2 text-[14.5px] font-medium">
              {BYO_LINKS.map((l) => (
                <li key={l.href}>
                  <a href={l.href} target="_blank" rel="noreferrer" className={link}>
                    {l.label}
                  </a>
                </li>
              ))}
            </ul>
          </div>

          <div className="min-w-0 self-start overflow-hidden rounded-xl border border-line bg-surface-2">
            <p className="border-b border-line px-4 py-2.5 font-mono text-[12px] text-muted">
              /api/stepstitch/v1
            </p>
            <dl className="divide-y divide-line">
              {BYO_ROUTES.map((r) => (
                <div
                  key={r.route}
                  className="grid gap-1 px-4 py-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-baseline sm:gap-6"
                >
                  <dt className="min-w-0 font-mono text-[12.5px] text-fg [overflow-wrap:anywhere]">
                    {r.route}
                  </dt>
                  <dd className="text-[13px] text-muted">{r.what}</dd>
                </div>
              ))}
            </dl>
          </div>
        </div>
      </div>
    </section>
  );
}
