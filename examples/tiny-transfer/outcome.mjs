/**
 * Did this run answer the question, and how?
 *
 * Playwright exits 1 for a failed assertion, and also for a timeout, an app that is not there
 * and a browser that will not start. Only the first says the bug is present. This is the same
 * function the generated CI workflow uses, kept identical by service/tests/test_ci_referee.py.
 *
 * Returns { passed: true | false }, or { why } when the run proves nothing.
 */
import fs from "node:fs"

export function answer(file, exitedCleanly) {
  let report;
  try {
    report = JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch (e) {
    return { why: 'Playwright wrote no readable report' };
  }
  const text = (e) => String((e && e.message) || '').replace(/\u001b\[[0-9;]*m/g, '');
  const results = [];
  const walk = (suite) => {
    for (const spec of suite.specs || []) {
      for (const test of spec.tests || []) results.push(...(test.results || []));
    }
    (suite.suites || []).forEach(walk);
  };
  (report.suites || []).forEach(walk);
  const outside = (report.errors || []).map(text);
  if (outside.length) return { why: outside[0] || 'Playwright could not run it' };
  if (results.length !== 1) return { why: results.length + ' test results, expected 1' };
  const errors = (results[0].errors || []).map(text);
  if (results[0].status === 'passed' && exitedCleanly) return { passed: true };
  const asserted = (m) => /^(Error: )?expect\(/m.test(m);
  if (results[0].status === 'failed' && errors.length && errors.every(asserted)) {
    return { passed: false };
  }
  return { why: results[0].status + ': ' + (errors[0] || 'no reason given') };
}
