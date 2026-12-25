"""Pure verification verdict logic.

StepStitch never runs code; the customer's CI runs the deterministic repro and reports
pass/fail. The verdict is derived from the pre-fix run (the repro should FAIL — the bug is
present) and the post-fix run (it should PASS — the bug is gone). Only red->green is a
confirmed fix.

**The referee.** CI is run by the same repository the fixing agent edits, so a pass/fail
report alone can be gamed: edit the spec, add specs, loosen retries or testDir in the repo's
own Playwright config, edit the workflow. :func:`referee_verdict` overrides the outcome when
the report cannot be trusted to be about the reproduction StepStitch compiled:

  repro_mismatch       the spec CI ran is not the one StepStitch compiles for this trace
  tests_modified       the fix changed tests, test config or CI (the run may judge itself)
  unverified_template  the report came from a workflow too old to carry the referee fields;
                       only a would-be ``confirmed_fixed`` is downgraded — never confirmed

Precedence when several apply: repro_mismatch > tests_modified > unverified_template.
None of these is ever a confirmed fix — ``CONFIRMED_VERDICTS`` is the one set to test.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Sequence

VERDICT_NOT_REPRODUCED = "not_reproduced"          # pre-fix run passed -> repro is invalid
VERDICT_REPRODUCED_UNFIXED = "reproduced_unfixed"  # pre failed, no post yet
VERDICT_NOT_FIXED = "not_fixed"                     # pre failed, post still failed
VERDICT_CONFIRMED_FIXED = "confirmed_fixed"         # pre failed -> post passed (red->green)
# Referee verdicts: the report is not admissible evidence of a fix (see module docstring).
VERDICT_REPRO_MISMATCH = "repro_mismatch"           # CI ran a different spec than StepStitch's
VERDICT_TESTS_MODIFIED = "tests_modified"           # the fix touched tests / test config / CI
VERDICT_UNVERIFIED_TEMPLATE = "unverified_template"  # old workflow: red->green, not refereed

ALL_VERDICTS = frozenset({
    VERDICT_NOT_REPRODUCED,
    VERDICT_REPRODUCED_UNFIXED,
    VERDICT_NOT_FIXED,
    VERDICT_CONFIRMED_FIXED,
    VERDICT_REPRO_MISMATCH,
    VERDICT_TESTS_MODIFIED,
    VERDICT_UNVERIFIED_TEMPLATE,
})

# The ONLY verdicts that mean "fixed". Everything downstream (execution state, the board,
# Fix Memory, the corpus default) tests membership here or equality with confirmed_fixed.
CONFIRMED_VERDICTS = frozenset({VERDICT_CONFIRMED_FIXED})

# Reports that say nothing reliable about the fix. Never confirmed, never Fix Memory.
INADMISSIBLE_VERDICTS = frozenset({
    VERDICT_REPRO_MISMATCH,
    VERDICT_TESTS_MODIFIED,
    VERDICT_UNVERIFIED_TEMPLATE,
})

# The oldest generated CI workflow (github_bridge/workflow.py) whose report can confirm a
# fix. Version 2 was the first to run the hash-pinned spec under its own Playwright config and
# to report which test files the fix changed, but it read any non-zero exit as a failing test.
# Version 3 reports a failure only for a failed assertion.
REFEREE_MIN_TEMPLATE_VERSION = 3


def is_confirmed(verdict: Optional[str]) -> bool:
    """True only for a verdict that is a confirmed fix."""
    return verdict in CONFIRMED_VERDICTS


def _norm_sha(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    v = value.strip().lower()
    if v.startswith("sha256:"):
        v = v[len("sha256:"):]
    return v or None


def derive_verdict(pre_passed: bool, post_passed: Optional[bool]) -> str:
    """Map a (pre-fix, post-fix) repro outcome to a verdict."""
    if pre_passed:
        return VERDICT_NOT_REPRODUCED
    if post_passed is None:
        return VERDICT_REPRODUCED_UNFIXED
    return VERDICT_CONFIRMED_FIXED if post_passed else VERDICT_NOT_FIXED


def referee_verdict(
    outcome: str,
    *,
    expected_script_sha256: Optional[str],
    script_sha256: Optional[str],
    changed_test_paths: Optional[Sequence[str]],
    template_version: Optional[int],
) -> str:
    """Apply the CI referee to an outcome from :func:`derive_verdict`.

    ``expected_script_sha256`` is the sha256 of the spec StepStitch compiles for the trace
    NOW; the other three are what the CI report claimed. Precedence:

    1. a reported hash that differs from the expected one -> ``repro_mismatch``
    2. any reported changed test / test-config / CI path  -> ``tests_modified``
    3. a would-be ``confirmed_fixed`` that was not fully refereed (no hash, no template
       version, a template older than ``REFEREE_MIN_TEMPLATE_VERSION``, or no
       changed-paths list) -> ``unverified_template``

    1 and 2 replace any outcome: the run is not evidence either way. 3 only stops a
    confirmation; an old workflow's not_fixed / not_reproduced still reads as before.
    """
    reported = _norm_sha(script_sha256)
    if reported is not None and reported != _norm_sha(expected_script_sha256):
        return VERDICT_REPRO_MISMATCH
    if changed_test_paths:
        return VERDICT_TESTS_MODIFIED
    refereed = (
        reported is not None
        and template_version is not None
        and template_version >= REFEREE_MIN_TEMPLATE_VERSION
        and changed_test_paths is not None
    )
    if outcome == VERDICT_CONFIRMED_FIXED and not refereed:
        return VERDICT_UNVERIFIED_TEMPLATE
    return outcome


@dataclass(frozen=True)
class VerificationResult:
    trace_id: str
    pre_passed: bool
    post_passed: Optional[bool]
    verdict: str
    fix_ref: Optional[str] = None
    run_url: Optional[str] = None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "pre_passed": self.pre_passed,
            "post_passed": self.post_passed,
            "verdict": self.verdict,
            "fix_ref": self.fix_ref,
            "run_url": self.run_url,
        }
