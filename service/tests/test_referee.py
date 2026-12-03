"""The referee cannot be satisfied by gaming the visible test.

Two properties, owner-approved 2026-11-28:

1. Repro confidence. A reproduction is handed to an agent only when every one of at least
   REFEREE_RUNS runs failed, and a fix is confirmed only when every run passed. Mixed
   results were already inconclusive; what is new is that a single lucky run can no longer
   stand in for the evidence.
2. A held-out test. The same steps under a stricter oracle (any server error, any uncaught
   page error, anywhere in the flow), frozen beside the visible test and never served to
   an agent. A fix that satisfies the visible assertions without fixing the flow fails it.
"""
from stepstitch_service.compiler import generate_playwright_test
from stepstitch_service.fixcheck import (
    FIXED,
    HELD_OUT_FAILED,
    STILL_FAILING,
    FixVerdict,
    judge_held_out,
)
from stepstitch_service.fixproof import build_fixproof_statement
from stepstitch_service.runner import (
    INCONCLUSIVE,
    NOT_REPRODUCED,
    REFEREE_RUNS,
    REPRODUCED,
    ReproductionResult,
    RunAttempt,
    referee_counts,
)

STEPS = [
    {"timestamp": "t", "type": "navigation", "route": "/transfer", "label": "[masked]"},
    {"timestamp": "t", "type": "click", "route": "/transfer",
     "target": '[data-testid="submit"]', "label": "[masked]"},
    {"timestamp": "t", "type": "api_error", "route": "/transfer",
     "metadata": {"endpoint": "/api/transfer", "status": 500, "method": "POST"}},
]


def _result(verdict, passed_runs):
    runs = [RunAttempt(index=i, exit_code=0 if p else 1, passed=p, timed_out=False,
                       duration_seconds=1.0, transcript="") for i, p in enumerate(passed_runs)]
    return ReproductionResult(verdict=verdict, session_id="s", script_sha256="a" * 64,
                              runs=runs, detail="")


# --- 1. confidence ---------------------------------------------------------------------


def test_the_referee_runs_at_least_five_times():
    assert REFEREE_RUNS == 5


def test_counts_say_how_many_runs_failed_and_whether_all_did():
    red = referee_counts(_result(REPRODUCED, [False] * 5))
    assert red == {"runs": 5, "failed": 5, "passed": 0, "unanimous": True}
    mixed = referee_counts(_result(INCONCLUSIVE, [False, False, True, False, False]))
    assert mixed["failed"] == 4 and mixed["unanimous"] is False
    green = referee_counts(_result(NOT_REPRODUCED, [True] * 5))
    assert green == {"runs": 5, "failed": 0, "passed": 5, "unanimous": True}


def test_runs_that_never_ran_are_not_failures_and_never_unanimous():
    res = _result(INCONCLUSIVE, [False] * 5)
    for attempt in res.runs:
        attempt.errored = True
    counts = referee_counts(res)
    assert counts == {"runs": 5, "failed": 0, "passed": 0, "unanimous": False}


def test_timed_out_runs_are_not_failures_and_never_unanimous():
    # Five timeouts used to read "failed 5 of 5, unanimous" on an INCONCLUSIVE verdict.
    res = _result(INCONCLUSIVE, [False] * 5)
    for attempt in res.runs:
        attempt.timed_out = True
    from stepstitch_service.runner import derive_verdict

    assert derive_verdict(res.runs) == (INCONCLUSIVE, False)   # the verdict is unchanged
    assert referee_counts(res) == {"runs": 5, "failed": 0, "passed": 0, "unanimous": False}


def test_too_few_runs_are_never_unanimous_evidence():
    # One run that failed is a single observation, not a reproduction an agent should get.
    assert referee_counts(_result(REPRODUCED, [False]))["unanimous"] is False


# --- 2. the held-out test --------------------------------------------------------------


def test_the_held_out_test_watches_the_whole_flow():
    visible = generate_playwright_test("t1", STEPS, "http://127.0.0.1:4321")
    held = generate_playwright_test("t1", STEPS, "http://127.0.0.1:4321", strict_oracle=True)
    assert "heldOutServerErrors" not in visible
    assert "page.on('response'" in held and "r.status() >= 500" in held
    assert "page.on('pageerror'" in held
    assert "'no server error anywhere in the flow'" in held
    assert "'no uncaught page error anywhere in the flow'" in held
    # Superset: every visible assertion is still there, so held-out red implies visible red.
    for line in visible.splitlines():
        if line.strip().startswith("expect("):
            assert line in held


def test_the_held_out_test_collects_numbers_not_reporter_text():
    held = generate_playwright_test("t1", STEPS, "http://127.0.0.1:4321", strict_oracle=True)
    assert "heldOutServerErrors.push(r.status())" in held
    assert "heldOutPageErrors += 1" in held


def test_the_default_compile_is_unchanged_by_the_new_flag():
    a = generate_playwright_test("t1", STEPS, "http://127.0.0.1:4321")
    b = generate_playwright_test("t1", STEPS, "http://127.0.0.1:4321", strict_oracle=False)
    assert a == b


def _fixed():
    return FixVerdict(verdict=FIXED, detail="visible test passes", script_sha256="a" * 64)


def test_a_fix_the_held_out_test_rejects_is_not_a_fix():
    verdict, result = judge_held_out(_fixed(), held=_result(REPRODUCED, [False] * 5),
                                     armed=True)
    assert verdict.verdict == HELD_OUT_FAILED and result == "failed"
    assert "stricter" in verdict.detail


def test_an_inconclusive_held_out_run_blocks_too():
    mixed = _result(INCONCLUSIVE, [True, False, True, False, True])
    verdict, result = judge_held_out(_fixed(), held=mixed, armed=True)
    assert verdict.verdict == HELD_OUT_FAILED and result == "inconclusive"


def test_a_fix_both_tests_accept_stays_fixed():
    verdict, result = judge_held_out(_fixed(), held=_result(NOT_REPRODUCED, [True] * 5),
                                     armed=True)
    assert verdict.verdict == FIXED and result == "passed"


def test_an_unarmed_held_out_test_is_reported_not_silently_counted():
    verdict, result = judge_held_out(_fixed(), held=None, armed=False)
    assert verdict.verdict == FIXED and result == "not_applicable"


def test_the_held_out_test_only_judges_a_visible_pass():
    still = FixVerdict(verdict=STILL_FAILING, detail="", script_sha256="a" * 64)
    verdict, result = judge_held_out(still, held=None, armed=True)
    assert verdict.verdict == STILL_FAILING and result == "not_run"


# --- 3. the proof says how much evidence there was -------------------------------------


def _statement(**extra):
    return build_fixproof_statement(
        trace_id="t1", subject_name="app", fixed_commit="b" * 40,
        frozen_test_sha256="a" * 64, pre_passed=False, post_passed=True,
        verdict="confirmed_fixed", policy="financial-services-enterprise",
        verifier_identity="admin", evidence_grade="measured",
        issued_at="2026-11-28T00:00:00+00:00", **extra)


def test_the_proof_binds_the_run_counts_and_the_held_out_result():
    referee = {"red_runs": 5, "red_failures": 5, "runs": 5, "runs_passed": 5,
               "held_out": "passed"}
    predicate = _statement(referee=referee)["predicate"]
    assert predicate["referee"] == referee


def test_a_proof_without_referee_evidence_is_byte_identical_to_before():
    assert "referee" not in _statement()["predicate"]
