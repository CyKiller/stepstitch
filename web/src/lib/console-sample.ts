/**
 * The words in the home page's console picture, taken from the console itself.
 *
 * The picture is the failure page `npx stepstitch start --demo` shows once the guide is
 * done: the demo bank's transfer failure, reproduced and then fixed. Every string here is
 * what the console renders for that failure, so `web/tests/home.test.ts` checks each one
 * against its source:
 *
 * - the title is `humanize.plain_summary` of the demo's seeded report
 *   (`host/demo_mode.py`: route /accounts/:id/transfer, button [data-testid=send], HTTP 500);
 * - the stage words are the console's VOCAB and `humanize.STAGE_LABELS`;
 * - the before, after and hidden-check cards are `failureTop` in `host/dashboard.py`;
 * - the diff is `host/demo_bank/fix.patch`, line for line.
 *
 * The fix commit's hash is left out on purpose: the demo makes a fresh commit on every
 * machine, so any hash printed here would be one nobody will ever see. The console's own
 * wording for that case is "After the fix".
 */

export const CONSOLE_URL = "127.0.0.1:8321/dashboard";

export const CONSOLE_TITLE = "Transfer: the server errored after Send";

/** The lifecycle strip, in order: the console's LIFECYCLE labels. */
export const LIFECYCLE = ["Reported", "Test written", "Fails as reported", "Fix verified"] as const;

/** Status pill text per stage (VOCAB.draft + ", not run yet", VOCAB.reproduced, VOCAB.confirmed_fixed). */
export const STATUS = {
  written: "Test written, not run yet",
  failing: "Fails as reported",
  fixed: "Fix verified",
} as const;

export const FACTS = ["1 person affected", "last seen today"] as const;

/** Notes under the strip, as the console words them before and after each stage is reached. */
export const NOTES = {
  reported: "today",
  written: "a Playwright test",
  failingPending: "run it 5 times",
  fixedPending: "after the fix",
} as const;

/** The before, after and hidden-check cards. */
export const CARDS = {
  before: { label: "Before the fix", caption: "The bug, as reported" },
  after: { label: "After the fix", caption: "Same test, byte for byte" },
  hidden: { label: "Hidden check", caption: "Never shown to any agent" },
  notRunYet: "Not run yet",
  hiddenNotRun: "Not run",
  hiddenPassed: "Passed",
} as const;

/** service/stepstitch_service/host/demo_bank/fix.patch, the hunk that matters. */
export const FIX = {
  file: "transfer.py",
  message: "Round the amount before the ledger call",
  context: "def transfer(account_id, amount):",
  removed: "    ledger.post(account_id, amount)",
  added: "    ledger.post(account_id, round(amount, 2))",
} as const;
