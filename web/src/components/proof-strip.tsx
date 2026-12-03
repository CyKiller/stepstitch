import { BENCHMARK, REFEREE_RUNS } from "@/lib/proof";
import { GITHUB_URL } from "@/lib/links";

const numbers = [
  {
    value: `${REFEREE_RUNS} of ${REFEREE_RUNS}`,
    body: "runs must fail before a test counts. A dead app never counts as a bug.",
  },
  {
    value: BENCHMARK.scriptTime.stepstitch,
    body: "script time the SDK adds to the benchmark page.",
    compare: `rrweb adds ${BENCHMARK.scriptTime.rrweb} on the same page`,
  },
  {
    value: BENCHMARK.capture.stepstitch,
    body: "held in memory for the benchmark session. Structure only, never the page.",
    compare: `rrweb holds ${BENCHMARK.capture.rrweb} of the same session`,
  },
  {
    value: "Offline",
    body: "is where anyone can check the signed proof, with one command. No StepStitch server needed.",
  },
];

/** Four numbers the repository measured, with the document they come from. */
export function ProofStrip() {
  return (
    <section aria-labelledby="proof-heading" className="border-b border-line">
      <div className="mx-auto max-w-7xl px-4 py-14 sm:px-6 md:py-20">
        <h2 id="proof-heading" className="sr-only">
          What the repository measured
        </h2>
        <dl className="grid gap-px overflow-hidden rounded-2xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-4">
          {numbers.map((n) => (
            <div
              key={n.value}
              data-testid="proof-number"
              className="grid content-start gap-2 bg-surface p-5 sm:p-6"
            >
              <dt className="text-[2rem] font-semibold leading-none tracking-[-0.03em] tabular-nums text-fg">
                {n.value}
              </dt>
              <dd className="text-[14.5px] leading-relaxed text-muted">
                {n.body}
                {n.compare ? (
                  <span className="mt-2 block text-[13px] text-muted/90">{n.compare}</span>
                ) : null}
              </dd>
            </div>
          ))}
        </dl>
        <p className="mt-4 text-[13px] leading-relaxed text-muted">
          Source:{" "}
          <a
            href={`${GITHUB_URL}/blob/main/${BENCHMARK.doc}`}
            target="_blank"
            rel="noreferrer"
            className="font-mono text-[12.5px] text-accent underline-offset-4 hover:underline"
          >
            {BENCHMARK.doc}
          </a>
          , {BENCHMARK.date}: StepStitch {BENCHMARK.stepstitchVersion} against rrweb{" "}
          {BENCHMARK.rrwebVersion}, median of {BENCHMARK.runs} runs, with its script and raw
          results in the repository.
        </p>
      </div>
    </section>
  );
}
