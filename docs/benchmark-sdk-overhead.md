# Benchmark: what the SDK costs a page

**Run it yourself:**

```bash
npm ci && npm run build                       # the SDK under test is this repo's dist/
cd benchmarks/sdk-overhead
npm ci && npx playwright-core install chromium
node run.mjs                                  # --runs 5 --seconds 6 by default; --json for raw
```

Session-replay SDKs record the DOM. Users report what that costs: one PostHog issue measured
its recorder at about 55% of main-thread time ([posthog-js#3273](https://github.com/PostHog/posthog-js/issues/3273)).
StepStitch records footsteps instead: a selector, a route template and an event type per
interaction, never the DOM and never values. This benchmark measures that difference on one
page, with one workload, and publishes the raw numbers.

## Result (2026-11-29, StepStitch 0.13.0 vs rrweb 2.2.2, Chromium 159, median of 5 runs)

| Added to the page | StepStitch | rrweb (DOM recorder) |
|---|---|---|
| Script time | **+4 ms** | +314 ms |
| JS heap, after GC | **+92 KB** | +7.5 MB |
| Capture held in memory | **6.5 KB** | 2.6 MB |
| Library size, gzip | **6.8 KB** | 86 KB |
| Long tasks (>50 ms) | **0** | 1 |

Raw numbers, every run: [`benchmarks/sdk-overhead/results-2026-11-29.json`](../benchmarks/sdk-overhead/results-2026-11-29.json).

**Main-thread task time is not in the headline**, on purpose. It includes layout and paint
for a page that changes every 16 ms. On the machine that produced these numbers (a Windows 11
development laptop) it varied between runs by more than any difference between variants:
the page alone took 3.7–6.3 s, with StepStitch 3.8–5.5 s and with rrweb 4.0–5.5 s. A
difference inside those ranges is noise. The script-time, heap and capture figures are stable
run to run (see the raw file). Run it on a quiet machine and the task-time column may tell
you more.

## What was measured

- **The page:** a 1,000-row, five-column table that never stops changing: every 16 ms it
  rewrites 40 cells, toggles 10 row classes, adds one row and removes one. Twenty buttons and
  ten text fields sit above it.
- **The user:** while the page churns, the driver clicks 60 buttons and types into 20 fields.
  Both the page's mutations and the driver's actions are seeded, so every variant sees the same
  sequence.
- **Three variants,** run interleaved (none, StepStitch, rrweb, then again) in fresh browser
  contexts, so drift on the machine lands on all three:
  - **none:** the page alone. Every "added" figure is measured against it.
  - **StepStitch:** the SDK from `dist/`, consent granted, default settings.
  - **rrweb:** `rrweb.record()` with default settings, every event kept in memory, which is
    how replay tools that build on it capture a page before uploading.
- **Measured from before navigation to the end of the workload** through the Chrome DevTools
  Protocol (`Performance.getMetrics`: `ScriptDuration`, `TaskDuration`, `JSHeapUsedSize` after
  a forced GC), long tasks through a `PerformanceObserver`, and the capture as the UTF-8 size
  of what each variant holds.

## What this does not say

- **It is not a race against a vendor's product.** rrweb is the open-source recorder many
  replay products build on; a product may batch, sample or compress differently.
- **The capture sizes measure different things.** A footstep trail and a DOM recording answer
  different questions. A recording can show the page; StepStitch's trail cannot, by design. It
  is the smaller surface that makes the privacy posture possible.
- **StepStitch's capture is bounded.** The SDK keeps at most 50 footsteps by default, so its
  memory does not grow with session length. rrweb's default keeps everything, so its figures
  grow with the workload; a longer session widens the gap.
- **One page, one machine.** Change the page in `run.mjs`, rerun, and publish what you get.
