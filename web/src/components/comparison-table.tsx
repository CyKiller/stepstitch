import {
  COMPARISON_AS_OF,
  COMPARISON_AS_OF_TEXT,
  COMPARISON_ROWS,
  COMPARISON_TOOLS,
  NOT_STATED,
  type ComparisonRow,
  type ComparisonTool,
} from "@/lib/claims";
import { GITHUB_URL } from "@/lib/links";

const srcLink =
  "text-[12px] text-muted underline decoration-fg/25 underline-offset-[3px] hover:text-fg hover:decoration-fg/60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

type Other = Exclude<ComparisonTool, "stepstitch">;

/** One cell: the documented statement and the link that documents it. */
function Cell({ row, tool, name }: { row: ComparisonRow; tool: ComparisonTool; name: string }) {
  if (tool === "stepstitch") {
    return (
      <span className="grid gap-1.5">
        <span className="text-fg">{row.stepstitch.text}</span>
        <a
          href={`${GITHUB_URL}/blob/main/${row.stepstitch.evidence}`}
          target="_blank"
          rel="noreferrer"
          data-evidence={row.stepstitch.evidence}
          aria-label={`Evidence for StepStitch, ${row.label}: ${row.stepstitch.evidence}`}
          className={`${srcLink} w-fit font-mono [overflow-wrap:anywhere]`}
        >
          {row.stepstitch.evidence.split("/").pop()}
        </a>
      </span>
    );
  }
  const cell = row.others[tool as Other];
  if (!cell) {
    return (
      <span data-not-stated className="text-muted">
        {NOT_STATED}
      </span>
    );
  }
  return (
    <span className="grid gap-1.5">
      <span className="text-fg/90">{cell.text}</span>
      <a
        href={cell.source}
        target="_blank"
        rel="noreferrer"
        data-source={cell.source}
        aria-label={`Source for ${name}, ${row.label}: ${cell.source}`}
        className={`${srcLink} w-fit`}
      >
        Source
      </a>
    </span>
  );
}

/**
 * The sourced comparison: every cell is the vendor's own documented behaviour with the
 * page that says it, or "Not stated in their docs". A table on wide screens; on narrower
 * ones the same cells, grouped by question, so nothing scrolls sideways.
 */
export function ComparisonTable() {
  return (
    <div data-testid="comparison">
      <p className="text-[13.5px] text-muted">
        As of <time dateTime={COMPARISON_AS_OF}>{COMPARISON_AS_OF_TEXT}</time>, from each
        vendor&apos;s own documentation.
      </p>

      {/* Wide screens: one table, StepStitch first. */}
      <div className="mt-4 hidden overflow-hidden rounded-2xl border border-line bg-surface lg:block">
        <table className="w-full table-fixed border-collapse text-left text-[13.5px] leading-relaxed">
          <caption className="sr-only">
            StepStitch, Jam, Sentry, Replay.io, Momentic and PostHog Replay compared on six
            questions, as of {COMPARISON_AS_OF_TEXT}
          </caption>
          <colgroup>
            <col className="w-[11.5rem]" />
            {COMPARISON_TOOLS.map((t) => (
              <col key={t.id} />
            ))}
          </colgroup>
          <thead>
            <tr className="border-b border-line">
              <td className="px-4 py-3.5" />
              {COMPARISON_TOOLS.map((t) => (
                <th
                  key={t.id}
                  scope="col"
                  className={`px-4 py-3.5 align-bottom text-[14px] font-semibold ${
                    t.id === "stepstitch"
                      ? "bg-[color-mix(in_oklab,var(--accent-solid)_7%,var(--surface))] text-accent"
                      : "text-fg"
                  }`}
                >
                  {t.name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {COMPARISON_ROWS.map((row) => (
              <tr key={row.id} data-row={row.id} className="border-b border-line align-top last:border-0">
                <th scope="row" className="px-4 py-4 text-[14px] font-medium leading-snug text-fg">
                  {row.label}
                </th>
                {COMPARISON_TOOLS.map((t) => (
                  <td
                    key={t.id}
                    className={`px-4 py-4 ${
                      t.id === "stepstitch"
                        ? "bg-[color-mix(in_oklab,var(--accent-solid)_7%,var(--surface))]"
                        : ""
                    }`}
                  >
                    <Cell row={row} tool={t.id} name={t.name} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Narrower screens: the same cells, one question at a time. */}
      <div className="mt-6 grid gap-10 lg:hidden">
        {COMPARISON_ROWS.map((row) => (
          <section key={row.id} aria-labelledby={`cmp-${row.id}`}>
            <h3 id={`cmp-${row.id}`} className="text-lg font-semibold tracking-[-0.015em] text-fg">
              {row.label}
            </h3>
            <dl className="mt-3 divide-y divide-line border-y border-line text-[14.5px] leading-relaxed">
              {COMPARISON_TOOLS.map((t) => (
                <div
                  key={t.id}
                  className={`grid gap-1 py-3.5 sm:grid-cols-[10rem_minmax(0,1fr)] sm:gap-4 ${
                    t.id === "stepstitch" ? "-mx-3 rounded-lg bg-[color-mix(in_oklab,var(--accent-solid)_7%,var(--surface))] px-3" : ""
                  }`}
                >
                  <dt className={`font-medium ${t.id === "stepstitch" ? "text-accent" : "text-fg"}`}>
                    {t.name}
                  </dt>
                  <dd className="min-w-0">
                    <Cell row={row} tool={t.id} name={t.name} />
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
      </div>
    </div>
  );
}
