"""The customer-side CI workflow that runs a StepStitch repro and confirms it.

Customers drop this into ``.github/workflows/stepstitch-repro.yml`` in their repo. It is a
template string (not executed by StepStitch).

**Red is measured, not assumed.** The workflow checks out the pre-fix ref and runs the
reproduction there, then checks out the fix ref and runs it again. Both outcomes are reported,
so ``confirmed_fixed`` means StepStitch actually observed the test fail before the fix and
pass after it. An earlier version of this template hardcoded ``pre_passed: false`` — a verdict
resting on an assumed red half is not evidence.

**The fixing agent is not the referee** (since template version 2). The repository this runs in is
the one the fixing agent edits, so version 1 could be gamed without StepStitch noticing: the
fix branch could edit the downloaded spec, add specs beside it, change retries or testDir in
the repo's own playwright.config, or edit this workflow. Version 2:

  - downloads the spec into ``$RUNNER_TEMP/stepstitch/`` — outside every test directory of
    the repository — and checks its sha256 against the ``X-StepStitch-Script-SHA256`` header
    StepStitch served it with; a mismatch fails the job and nothing is reported;
  - installs its own Playwright there and runs the spec under a StepStitch-written config
    (``retries: 0``, ``workers: 1``, ``testDir`` = that directory), never the repo's config;
  - lists the files the fix changed (``git diff --name-only --no-renames base...fix``) that
    are tests, test config or CI (``CHANGED_TEST_PATH_ERE``), a moved test included;
  - reports ``script_sha256``, ``changed_test_paths`` and ``template_version`` to /verify,
    where StepStitch recompiles the spec and rules (verification/verdict.py::referee_verdict):
    a different hash is ``repro_mismatch``, any changed test path is ``tests_modified``, and
    a report without these fields (a version-1 workflow) can never be ``confirmed_fixed`` —
    it lands as ``unverified_template``. Regenerate older copies of this file.

**A half counts only if the test reached an answer** (template version 3). Playwright exits 1
for a failed assertion, and also for a timeout, an app that was not there and a browser that
would not start. Version 2 read every one of those as "the bug is present", so a slow red half
followed by a normal green half was recorded as a confirmed fix. Version 3 reads Playwright's
JSON report: a pass is a pass, a failed ``expect`` is a failure, and anything else reports
nothing.

Secrets the customer sets:
  STEPSTITCH_BASE_URL      the StepStitch host. (Careful: the *host process* reads an env var
                           of the same name meaning the application under test — see
                           docs/DEPLOY.md.)
  STEPSTITCH_VERIFY_TOKEN  an agent token with the narrow ``verify`` scope: it may fetch a
                           reproduction and post a verdict, and nothing else. Issue it from
                           the console's Agents tab. Do not put the admin token here.

Repository variables:
  STEPSTITCH_APP_CMD       command that starts the app under test (default: ``npm run
                           stepstitch:app`` when that script exists)
  STEPSTITCH_APP_URL       where it listens (default http://localhost:3000)
"""
import re

# Bumped whenever the report the workflow sends changes meaning. /verify confirms a fix only
# from a template at least verification.verdict.REFEREE_MIN_TEMPLATE_VERSION.
REPRO_TEMPLATE_VERSION = 3

# Paths a fix must not touch for its own verification to count: tests, test config, CI. One
# POSIX ERE, used verbatim by the workflow's `grep -E` and by is_changed_test_path below, so
# the shell and the Python can never disagree about what a "test path" is.
CHANGED_TEST_PATH_ERE = (
    r"(^|/)(tests|test|__tests__|e2e)/"
    r"|^\.github/workflows/"
    r"|(^|/)[^/]*\.(spec|test)\.[^/]+$"
    r"|(^|/)(playwright|vitest|jest|cypress)\.config\.[^/]+$"
    r"|(^|/)(pytest\.ini|conftest\.py)$"
)
_CHANGED_TEST_PATH_RE = re.compile(CHANGED_TEST_PATH_ERE)


def is_changed_test_path(path: str) -> bool:
    """Whether a repository-relative path is a test, test config or CI file."""
    return _CHANGED_TEST_PATH_RE.search(path) is not None


# The repro run is identical in the red and green jobs. It is duplicated rather than factored
# into a composite action so a customer can read the whole thing in one file.
_RUN_REPRO_STEPS = r"""
      - uses: actions/setup-node@v4
        with: { node-version: "20" }
      - name: Install dependencies
        run: npm ci --no-audit --no-fund || npm install --no-audit --no-fund
      - name: Install the StepStitch Playwright (outside the repository)
        # The referee's runner lives in $RUNNER_TEMP/stepstitch, not the repo's node_modules:
        # the spec resolves @playwright/test from there, so a fix branch's package.json
        # cannot swap the test runner under the reproduction.
        run: |
          SS_DIR="$RUNNER_TEMP/stepstitch"
          mkdir -p "$SS_DIR/spec"
          cd "$SS_DIR"
          npm init -y > /dev/null
          npm i --no-audit --no-fund @playwright/test
          npx playwright install --with-deps chromium
      - name: Start the application under test
        env:
          APP_CMD: ${{ vars.STEPSTITCH_APP_CMD }}
          APP_URL: ${{ vars.STEPSTITCH_APP_URL || 'http://localhost:3000' }}
        run: |
          if [ -n "$APP_CMD" ]; then
            CMD="$APP_CMD"
          elif npm run 2>/dev/null | grep -qE '^ +stepstitch:app'; then
            CMD="npm run stepstitch:app"
          else
            echo "::error::No start command for the app under test. Add a 'stepstitch:app'"
            echo "::error::npm script, or set the STEPSTITCH_APP_CMD repository variable."
            exit 1
          fi
          echo "Starting the app under test: $CMD"
          nohup sh -c "$CMD" > /tmp/stepstitch-app.log 2>&1 &
          for _ in $(seq 1 60); do
            if curl -fsS -o /dev/null "$APP_URL"; then echo "app is up at $APP_URL"; exit 0; fi
            sleep 2
          done
          echo "::error::the app never became reachable at $APP_URL"
          cat /tmp/stepstitch-app.log || true
          exit 1
      - name: Fetch the hash-pinned StepStitch reproduction
        id: fetch
        env:
          BASE: ${{ secrets.STEPSTITCH_BASE_URL }}
          TOKEN: ${{ secrets.STEPSTITCH_VERIFY_TOKEN }}
          TRACE: ${{ github.event.inputs.trace_id }}
        run: |
          SS_DIR="$RUNNER_TEMP/stepstitch"
          curl -fsS -D "$SS_DIR/headers.txt" -o "$SS_DIR/repro.json" \
            -H "Authorization: Bearer $TOKEN" \
            "$BASE/api/stepstitch/v1/session/$TRACE/playwright"
          EXPECTED="$(tr -d '\r' < "$SS_DIR/headers.txt" \
            | awk -F': *' 'tolower($1) == "x-stepstitch-script-sha256" { print tolower($2) }' \
            | tail -n 1)"
          if [ -z "$EXPECTED" ]; then
            echo "::error::StepStitch sent no X-StepStitch-Script-SHA256 header."
            echo "::error::Refusing to run a reproduction that is not hash-pinned."
            exit 1
          fi
          python3 -c 'import json, sys; open(sys.argv[2], "wb").write(json.load(open(sys.argv[1], encoding="utf-8"))["playwright_code"].encode("utf-8"))' \
            "$SS_DIR/repro.json" "$SS_DIR/spec/repro.spec.ts"
          ACTUAL="$(sha256sum "$SS_DIR/spec/repro.spec.ts" | cut -d ' ' -f 1)"
          if [ "$ACTUAL" != "$EXPECTED" ]; then
            echo "::error::The reproduction's sha256 ($ACTUAL) does not match the pinned"
            echo "::error::X-StepStitch-Script-SHA256 ($EXPECTED). Not running it."
            exit 1
          fi
          echo "Pinned reproduction: sha256 $ACTUAL"
          echo "sha256=$ACTUAL" >> "$GITHUB_OUTPUT"
          cat > "$SS_DIR/playwright.config.js" <<'CONFIG'
          // Written by the StepStitch workflow, outside the repository. The repository's
          // own playwright.config is never read: retries, workers and testDir are fixed here.
          module.exports = {
            testDir: __dirname + '/spec',
            retries: 0,
            workers: 1,
            fullyParallel: false,
            forbidOnly: true,
            // Playwright's default 30s is short for a cold app on a shared runner.
            timeout: 120000,
            reporter: [['line'], ['json', { outputFile: __dirname + '/results.json' }]],
          };
          CONFIG
      - name: Run the pinned reproduction under the StepStitch config
        id: run
        continue-on-error: true
        run: |
          SS_DIR="$RUNNER_TEMP/stepstitch"
          cd "$SS_DIR"
          rm -f "$SS_DIR/results.json"
          npx playwright test --config "$SS_DIR/playwright.config.js"
      - name: Record the outcome
        id: result
        env:
          SCRIPT_SHA: ${{ steps.fetch.outputs.sha256 }}
          RUN_OUTCOME: ${{ steps.run.outcome }}
        run: |
          # The commit this half actually ran against — resolved from the checkout,
          # never assumed from an input. Carried into the /verify report so the
          # verification row (and any proof built on it) names real commits.
          echo "sha=$(git rev-parse HEAD)" >> "$GITHUB_OUTPUT"
          # The exact spec this half ran, already checked against StepStitch's pin.
          echo "script_sha256=$SCRIPT_SHA" >> "$GITHUB_OUTPUT"
          # Exit code 1 also means "timed out", "the app was not there" and "no browser".
          # Only a passed test or a failed assertion answers the question; anything else
          # leaves ran=false, and the report job records nothing.
          node - "$RUNNER_TEMP/stepstitch/results.json" >> "$GITHUB_OUTPUT" <<'JS'
          const fs = require('fs');
          function answer(file, exitedCleanly) {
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
          const got = answer(process.argv[2], process.env.RUN_OUTCOME === 'success');
          if (got.why === undefined) {
            console.log('ran=true\npassed=' + got.passed);
          } else {
            console.log('ran=false');
            console.error('::warning::The reproduction did not reach an answer: '
              + got.why.split('\n')[0].slice(0, 300));
          }
          JS
"""

_JOB_OUTPUTS = r"""    outputs:
      passed: ${{ steps.result.outputs.passed }}
      ran: ${{ steps.result.outputs.ran }}
      sha: ${{ steps.result.outputs.sha }}
      script_sha256: ${{ steps.result.outputs.script_sha256 }}
"""

_BOTH_RAN = "needs.red.outputs.ran == 'true' && needs.green.outputs.ran == 'true'"

STEPSTITCH_REPRO_WORKFLOW = (
    r"""# .github/workflows/stepstitch-repro.yml
# Generated by StepStitch (template version """ + str(REPRO_TEMPLATE_VERSION) + r""").
# Regenerate it rather than editing it: StepStitch only confirms fixes from this version on.
name: stepstitch-repro
on:
  workflow_dispatch:
    inputs:
      trace_id:
        description: StepStitch trace id
        required: true
      pre_ref:
        description: "Ref where the bug still exists (default: the commit before HEAD)"
        required: false
      fix_ref:
        description: "Ref containing the fix (default: the dispatched commit)"
        required: false
      issue_number:
        description: GitHub issue to label on a confirmed fix (optional)
        required: false
permissions:
  contents: read
  issues: write
jobs:
  # RED: the reproduction must FAIL here, or there was never a bug to fix.
  red:
    runs-on: ubuntu-latest
""" + _JOB_OUTPUTS + r"""    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }
      - name: Check out the pre-fix ref
        run: |
          REF="${{ github.event.inputs.pre_ref }}"
          if [ -z "$REF" ]; then REF="$(git rev-parse HEAD^)"; fi
          echo "Pre-fix ref: $REF"
          git checkout --detach "$REF"
"""
    + _RUN_REPRO_STEPS
    + r"""
  # GREEN: the same reproduction must PASS on the fix.
  green:
    runs-on: ubuntu-latest
""" + _JOB_OUTPUTS + r"""    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
          ref: ${{ github.event.inputs.fix_ref || github.sha }}
"""
    + _RUN_REPRO_STEPS
    + r"""
  report:
    needs: [red, green]
    if: always()
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        if: ${{ """ + _BOTH_RAN + r""" }}
        with: { fetch-depth: 0 }
      # A fix that edits tests, test config or CI may have rigged its own verdict. The
      # list is reported, not trusted away: any entry makes StepStitch record
      # tests_modified instead of a confirmed fix.
      - name: List the test, test-config and CI files the fix changed
        id: changed
        if: ${{ """ + _BOTH_RAN + r""" }}
        env:
          BASE_SHA: ${{ needs.red.outputs.sha }}
          FIX_SHA: ${{ needs.green.outputs.sha }}
        run: |
          for c in "$BASE_SHA" "$FIX_SHA"; do
            git cat-file -e "$c^{commit}" 2>/dev/null || git fetch --no-tags -q origin "$c"
          done
          # Into a file first, not a pipe: the default `bash -e` has no pipefail, and a
          # failed diff must stop the job, not report an empty (= clean) list.
          # --no-renames: a rename is listed by its new name only, which would hide a test
          # that was moved somewhere it no longer runs.
          git diff --name-only --no-renames -z "$BASE_SHA...$FIX_SHA" > "$RUNNER_TEMP/changed-all.z"
          tr '\0' '\n' < "$RUNNER_TEMP/changed-all.z" > "$RUNNER_TEMP/changed-all.txt"
          grep -E '""" + CHANGED_TEST_PATH_ERE + r"""' "$RUNNER_TEMP/changed-all.txt" \
            > "$RUNNER_TEMP/changed-tests.txt" || true
          COUNT="$(wc -l < "$RUNNER_TEMP/changed-tests.txt" | tr -d ' ')"
          PATHS="[$(head -n 200 "$RUNNER_TEMP/changed-tests.txt" \
            | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/\t/\\t/g' -e 's/.*/"&"/' \
            | paste -sd, -)]"
          if [ "$COUNT" != "0" ]; then
            echo "::warning::The fix changed $COUNT test, test-config or CI file(s)."
            echo "::warning::StepStitch will record tests_modified, not a confirmed fix."
            cat "$RUNNER_TEMP/changed-tests.txt"
          fi
          echo "count=$COUNT" >> "$GITHUB_OUTPUT"
          echo "paths=$PATHS" >> "$GITHUB_OUTPUT"
      # Report ONLY when both reproductions actually executed. A broken pipeline (bad ref, app
      # failed to boot, a spec that failed its hash check) must record nothing rather than a
      # spurious verdict.
      - name: Report the measured red -> green result to StepStitch
        id: report
        if: ${{ """ + _BOTH_RAN + r""" }}
        env:
          BASE: ${{ secrets.STEPSTITCH_BASE_URL }}
          TOKEN: ${{ secrets.STEPSTITCH_VERIFY_TOKEN }}
          TRACE: ${{ github.event.inputs.trace_id }}
          PRE: ${{ needs.red.outputs.passed }}
          POST: ${{ needs.green.outputs.passed }}
          RUN_URL: ${{ github.server_url }}/${{ github.repository }}/actions/runs/${{ github.run_id }}
          FIX_REF: ${{ github.event.inputs.fix_ref || github.sha }}
          BASE_SHA: ${{ needs.red.outputs.sha }}
          FIX_SHA: ${{ needs.green.outputs.sha }}
          RED_SCRIPT: ${{ needs.red.outputs.script_sha256 }}
          GREEN_SCRIPT: ${{ needs.green.outputs.script_sha256 }}
          CHANGED_TEST_PATHS: ${{ steps.changed.outputs.paths }}
        run: |
          if [ -z "$RED_SCRIPT" ] || [ "$RED_SCRIPT" != "$GREEN_SCRIPT" ]; then
            echo "::error::The red and green halves did not run the same pinned reproduction"
            echo "::error::(red=$RED_SCRIPT green=$GREEN_SCRIPT). Nothing was recorded."
            exit 1
          fi
          SCRIPT_SHA="$GREEN_SCRIPT"
          echo "measured: pre_passed=$PRE post_passed=$POST (base=$BASE_SHA fixed=$FIX_SHA)"
          echo "spec sha256=$SCRIPT_SHA changed test paths=$CHANGED_TEST_PATHS"
          curl -fsS -X POST -H "Authorization: Bearer $TOKEN" \
            -H "Content-Type: application/json" \
            "$BASE/api/stepstitch/v1/session/$TRACE/verify" \
            -o "$RUNNER_TEMP/verdict.json" \
            -d "{\"pre_passed\": $PRE, \"post_passed\": $POST, \"fix_ref\": \"$FIX_REF\", \"run_url\": \"$RUN_URL\", \"base_commit\": \"$BASE_SHA\", \"fixed_commit\": \"$FIX_SHA\", \"script_sha256\": \"$SCRIPT_SHA\", \"changed_test_paths\": $CHANGED_TEST_PATHS, \"template_version\": """
    + str(REPRO_TEMPLATE_VERSION) + r"""}"
          VERDICT="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["verdict"])' "$RUNNER_TEMP/verdict.json")"
          echo "StepStitch verdict: $VERDICT"
          echo "verdict=$VERDICT" >> "$GITHUB_OUTPUT"
          case "$VERDICT" in
            repro_mismatch|tests_modified|unverified_template)
              echo "::warning::StepStitch did not confirm this fix: $VERDICT" ;;
          esac
      - name: Explain why nothing was reported
        if: ${{ !(""" + _BOTH_RAN + r""") }}
        run: |
          echo "::warning::A reproduction run did not reach an answer, so no verdict was recorded."
          echo "::warning::The red and green jobs say why: a timeout, an unreachable app, a failed setup."
          echo "::warning::StepStitch stores only measured results."
      # Two distinct facts, now that both halves are measured:
      #   the reproduction really failed on the buggy ref  -> confirmed-repro
      #   ...and StepStitch confirmed the fix              -> confirmed-fix
      # confirmed-fix follows StepStitch's verdict, not the raw pass/fail: a green run of a
      # fix that touched its own tests is not a confirmed fix.
      - name: Label the issue stepstitch:confirmed-repro
        if: ${{ needs.red.outputs.passed == 'false' && github.event.inputs.issue_number != '' }}
        env:
          GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        run: gh issue edit "${{ github.event.inputs.issue_number }}" --add-label "stepstitch:confirmed-repro"
      - name: Label the issue stepstitch:confirmed-fix
        if: ${{ steps.report.outputs.verdict == 'confirmed_fixed' && github.event.inputs.issue_number != '' }}
        env:
          GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        run: gh issue edit "${{ github.event.inputs.issue_number }}" --add-label "stepstitch:confirmed-fix"
"""
)


# The FixProof merge gate. Customers drop this into
# ``.github/workflows/stepstitch-fixproof-gate.yml`` and mark the job a REQUIRED status
# check in branch protection (Settings -> Branches -> require status checks -> "fixproof").
# Branch protection itself is a repository setting; no workflow can turn it on.
#
# The check is deliberately OFFLINE: it needs no secret, no StepStitch host, and no trust
# in whoever produced the PR. The PR ends in a proof-only commit (docs/integrations/
# github.md): its parent is the exact tested code commit the signed proof names, and the
# head adds nothing but fixproof.json. `stepstitch proof gate` enforces the whole
# protocol — one parent, only-fixproof diff, subject == parent, signature against the
# policy's trusted keys — with read-only git queries.
#
# The second trust audit's hardenings, each load-bearing:
#   - `pull_request_target`: BOTH the workflow definition and the checkout come from
#     the protected base branch, so a PR can weaken neither the gate nor the policy
#     that judges it. Safe here BY CONSTRUCTION: the PR head is fetched as git DATA
#     and read with `git show`/`git diff` — no code from it is ever checked out,
#     installed, or executed, and the job holds no secrets to exfiltrate.
#   - the proof-only-commit protocol closes the loop the first design shipped with
#     (committing the proof moved the head the proof had to name): the proof's subject
#     is HEAD^, and HEAD^..HEAD may touch nothing but fixproof.json — so code after
#     the proof, or a stowaway file beside it, is refused.
#   - actions are pinned by commit SHA and the verifier by exact version — a floating
#     dependency inside a trust gate is a moving trust boundary.
_GATE_VERSION = "0.15.0"  # x-release-please-version

STEPSTITCH_FIXPROOF_GATE_WORKFLOW = r"""name: stepstitch fixproof gate

# pull_request_target: the gate DEFINITION and the checkout below are the protected
# base branch's — a PR cannot edit the workflow or the policy that judges it. The PR's
# commits are fetched as data only and never executed (see the fetch step).
on:
  pull_request_target:

permissions:
  contents: read

jobs:
  fixproof:
    name: no AI fix merges without proof
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      # The BASE branch (the default checkout on pull_request_target): supplies the
      # trusted proof-policy.json and the repository the head is fetched into.
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7
      - name: Fetch the PR head as data — never checked out, never executed
        run: git fetch --depth=2 origin "${{ github.event.pull_request.head.sha }}"
      - uses: actions/setup-python@5fda3b95a4ea91299a34e894583c3862153e4b97 # v7.0.0
        with: { python-version: "3.11" }
      - name: Install the pinned verifier
        run: pip install stepstitch-service==__STEPSTITCH_VERSION__
      - name: Enforce the proof-only-commit protocol against this PR's head
        # proof gate reads the head with `git show`/`git diff` only, requires it to be
        # a single-parent commit adding nothing but fixproof.json, and verifies the
        # signed proof with its subject bound to the parent — the tested code commit.
        run: |
          stepstitch proof gate "${{ github.event.pull_request.head.sha }}" \
            --policy proof-policy.json
""".replace("__STEPSTITCH_VERSION__", _GATE_VERSION)
