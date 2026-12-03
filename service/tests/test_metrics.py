"""Overview metrics — a dashboard that quietly computes the wrong number is worse than none."""
from __future__ import annotations

from stepstitch_service.metrics import (
    daily_series,
    open_shapes,
    people_affected,
    people_series,
    repeat_rate,
    stage_breakdown,
    summary,
    worst_hit_pages,
)
from stepstitch_service.shapes import STAGE_ORDER


def _shape(stage="untriaged", occurrences=1, first="2026-07-20T09:00:00+00:00",
           route="/checkout", prior=None, daily=None):
    return {"stage": stage, "occurrences": occurrences, "first_seen": first,
            "fingerprint": {"route": route}, "prior_fixes": prior or [],
            "daily": daily or {}}


DAYS = ["2026-07-18", "2026-07-19", "2026-07-20", "2026-07-21"]


# ---- open / affected --------------------------------------------------------------------

def test_fixed_shapes_are_not_open():
    shapes = [_shape(), _shape(stage="fixed"), _shape(stage="reproduced")]
    assert len(open_shapes(shapes)) == 2


def test_people_affected_sums_occurrences():
    assert people_affected([_shape(occurrences=4), _shape(occurrences=7)]) == 11


def test_people_affected_survives_missing_counts():
    assert people_affected([{"occurrences": None}, {}, _shape(occurrences=3)]) == 3


# ---- repeat rate ------------------------------------------------------------------------

def test_repeat_rate_counts_shapes_matching_a_prior_fix():
    shapes = [_shape(prior=[{"fix_ref": "PR-1"}]), _shape(), _shape(), _shape()]
    assert repeat_rate(shapes) == 25.0


def test_repeat_rate_on_an_empty_deployment_is_zero_not_a_crash():
    assert repeat_rate([]) == 0.0


# ---- daily series -----------------------------------------------------------------------

def test_daily_series_buckets_by_day():
    shapes = [
        _shape(first="2026-07-19T01:00:00+00:00"),
        _shape(first="2026-07-19T23:00:00+00:00"),
        _shape(first="2026-07-21T12:00:00+00:00"),
    ]
    assert daily_series(shapes, DAYS) == [0, 2, 0, 1]


def test_quiet_days_render_as_zero_rather_than_vanishing():
    # If absent days were dropped the axis would compress and a quiet week would look busy.
    series = daily_series([_shape(first="2026-07-21T00:00:00+00:00")], DAYS)
    assert series == [0, 0, 0, 1]
    assert len(series) == len(DAYS)


def test_series_ignores_shapes_outside_the_window():
    shapes = [_shape(first="2020-01-01T00:00:00+00:00")]
    assert daily_series(shapes, DAYS) == [0, 0, 0, 0]


# ---- stage breakdown --------------------------------------------------------------------

def test_stage_breakdown_follows_the_canonical_order_and_skips_empties():
    shapes = [_shape(stage="reproduced"), _shape(stage="reproduced"), _shape(stage="untriaged")]
    out = stage_breakdown(shapes, STAGE_ORDER)
    assert [row["stage"] for row in out] == ["untriaged", "reproduced"]
    assert [row["count"] for row in out] == [1, 2]


# ---- worst-hit pages --------------------------------------------------------------------

def test_pages_rank_by_people_not_by_failure_count():
    # One bug costing 300 people outranks six bugs costing one each — ranking by failure
    # count would inverted this and point the team at the wrong page.
    shapes = [_shape(route="/transfer", occurrences=300)] + [
        _shape(route="/search", occurrences=1) for _ in range(6)
    ]
    out = worst_hit_pages(shapes)
    assert out[0] == {"route": "/transfer", "people": 300}
    assert out[1] == {"route": "/search", "people": 6}


def test_pages_are_capped_and_deterministic():
    shapes = [_shape(route=f"/p{i}", occurrences=5) for i in range(9)]
    once = worst_hit_pages(shapes, limit=5)
    twice = worst_hit_pages(list(reversed(shapes)), limit=5)
    assert len(once) == 5
    assert once == twice          # ties broken by route, so the order never shuffles


def test_pages_skip_shapes_with_no_route():
    shapes = [{"fingerprint": {}, "occurrences": 9}, _shape(route="/x", occurrences=2)]
    assert worst_hit_pages(shapes) == [{"route": "/x", "people": 2}]


# ---- summary ----------------------------------------------------------------------------

def test_summary_is_internally_consistent():
    shapes = [
        _shape(stage="reproduced", occurrences=4, route="/transfer"),
        _shape(stage="untriaged", occurrences=2, route="/checkout"),
        _shape(stage="fixed", occurrences=9, route="/transfer"),
        _shape(stage="known_shape", occurrences=1, prior=[{"fix_ref": "PR-7"}]),
    ]
    s = summary(shapes, DAYS, STAGE_ORDER)
    assert s["total"] == 4
    assert s["open"] == 3                                   # everything but the fixed one
    assert s["open"] == sum(r["count"] for r in s["stages"])  # stages must add up to open
    assert s["fixed"] == 1
    assert s["people_affected"] == 7                        # 4 + 2 + 1, excluding the fixed
    assert s["repeat_rate"] == 25.0
    assert len(s["series"]) == len(DAYS)


def test_summary_on_an_empty_deployment():
    s = summary([], DAYS, STAGE_ORDER)
    assert s == {"open": 0, "people_affected": 0, "fixed": 0, "repeat_rate": 0.0,
                 "days": DAYS, "series": [0, 0, 0, 0], "new_shapes_series": [0, 0, 0, 0],
                 "stages": [], "pages": [], "total": 0}


def test_summary_charts_people_not_new_shapes():
    """The headline series must be people-per-day; new-shapes-per-day rides alongside it.

    These differ by an order of magnitude on real data — which is the entire reason the
    chart changed. Asserting both in one place stops a future edit quietly swapping them
    back and flattening the chart again.
    """
    shapes = [
        _shape(first="2026-07-18T00:00:00+00:00", occurrences=9,
               daily={"2026-07-18": 4, "2026-07-19": 5}),
        _shape(first="2026-07-20T00:00:00+00:00", occurrences=3,
               daily={"2026-07-20": 3}),
    ]
    s = summary(shapes, DAYS, STAGE_ORDER)
    assert s["series"] == [4, 5, 3, 0]              # people per day
    assert s["new_shapes_series"] == [1, 0, 1, 0]   # distinct failures first seen per day
    assert s["days"] == DAYS                        # the axis travels with the data


# ---- people series ----------------------------------------------------------------------

def test_people_series_sums_across_shapes_on_the_same_day():
    shapes = [_shape(daily={"2026-07-19": 2}), _shape(daily={"2026-07-19": 5})]
    assert people_series(shapes, DAYS) == [0, 7, 0, 0]


def test_people_series_zero_fills_quiet_days():
    """A day nobody reported is a zero, never a gap — otherwise a quiet week compresses
    the chart and makes a calm month look busy."""
    shapes = [_shape(daily={"2026-07-18": 1, "2026-07-21": 1})]
    assert people_series(shapes, DAYS) == [1, 0, 0, 1]


def test_people_series_ignores_days_outside_the_window():
    shapes = [_shape(daily={"2026-01-01": 99, "2026-07-20": 2})]
    assert people_series(shapes, DAYS) == [0, 0, 2, 0]


def test_people_series_survives_shapes_with_no_daily_tally():
    """Shapes predating the `daily` field, or with a null created_at, must not crash it."""
    assert people_series([{}, {"daily": None}, _shape(daily={"2026-07-20": 3})],
                         DAYS) == [0, 0, 3, 0]


def test_people_series_on_no_shapes_is_all_zeros():
    assert people_series([], DAYS) == [0, 0, 0, 0]


# ---- "Needs you" ------------------------------------------------------------------------
# The overview groups open failures by the next thing a person has to do. The router adds the
# fields below to each shape (frozen, red_runs, red_failures, red_verdict, held_out_failed,
# readiness_blocking, confirmed_at); a host that writes none of them leaves every shape in
# "waiting for the first run", never in "ready for a fix".
from datetime import datetime, timezone  # noqa: E402

from stepstitch_service.metrics import headline, needs_you  # noqa: E402

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def _n(sid, *, stage="reproduced", verdicts=(), frozen=False, red_runs=None, red_failures=None,
       red_verdict=None, blocking=False, held_out_failed=False, confirmed_at=None,
       occurrences=2, last_seen="2026-11-29T10:00:00+00:00"):
    return {"shape_id": sid, "plain_summary": f"summary {sid}", "stage": stage,
            "verdicts": list(verdicts), "occurrences": occurrences, "last_seen": last_seen,
            "frozen": frozen, "red_runs": red_runs, "red_failures": red_failures,
            "red_verdict": red_verdict, "readiness_blocking": blocking,
            "held_out_failed": held_out_failed, "confirmed_at": confirmed_at}


def _red(sid, **kw):
    return _n(sid, frozen=True, red_runs=5, red_failures=5, red_verdict="reproduced", **kw)


def test_groups_in_fixed_order_and_empty_groups_dropped():
    shapes = [
        _n("wait"),
        _n("set", blocking=True),
        _red("ready"),
        _n("bad", verdicts=["tests_modified"]),
        _n("done", stage="fixed", verdicts=["confirmed_fixed"]),
    ]
    groups = needs_you(shapes)
    assert [g["group"] for g in groups] == [
        "proof_failed", "ready_for_fix", "needs_setting", "waiting_first_run"]
    assert [i["shape_id"] for g in groups for i in g["items"]] == ["bad", "ready", "set", "wait"]
    item = groups[1]["items"][0]
    assert {k: item[k] for k in ("shape_id", "title", "people", "last_seen", "action")} == {
        "shape_id": "ready", "title": "summary ready", "people": 2,
        "last_seen": "2026-11-29T10:00:00+00:00", "action": "copy_for_agent"}
    # Plus the facts behind the row's one-line reason (additive keys).
    assert {k: item[k] for k in ("stage", "red_runs", "red_failures", "held_out_check",
                                 "proof", "blocker")} == {
        "stage": "reproduced", "red_runs": 5, "red_failures": 5, "held_out_check": None,
        "proof": None, "blocker": None}
    assert groups[0]["items"][0]["proof"] == "tests_modified"
    assert [g["items"][0]["action"] for g in groups] == [
        "review_fix", "copy_for_agent", "add_setting", "run_test"]
    # Nothing in a group, no group.
    assert [g["group"] for g in needs_you([_n("wait")])] == ["waiting_first_run"]
    assert needs_you([]) == []
    assert needs_you([_n("done", stage="fixed")]) == []


def test_held_out_failed_and_tests_modified_land_in_proof_failed():
    shapes = [
        _red("a", verdicts=["tests_modified"]),               # would otherwise be ready
        _red("b", held_out_failed=True),                      # the held-out result on file
        _n("c", verdicts=["held_out_failed"]),
        # Not "the fix failed its proof": CI ran another spec / an old workflow. Not proof_failed.
        _n("d", verdicts=["repro_mismatch"]),
        _n("e", verdicts=["unverified_template"]),
    ]
    groups = {g["group"]: [i["shape_id"] for i in g["items"]] for g in needs_you(shapes)}
    assert groups["proof_failed"] == ["a", "b", "c"]
    reasons = {i["shape_id"]: i["proof"] for g in needs_you(shapes) for i in g["items"]}
    assert reasons["a"] == "tests_modified" and reasons["b"] == "held_out_failed"
    assert groups["waiting_first_run"] == ["d", "e"]
    assert "ready_for_fix" not in groups


def test_a_fix_that_left_the_test_failing_is_a_failed_proof():
    # not_fixed: a fix was tried and the test still failed. That is "Fix failed its proof"
    # (review the fix), not "Waiting for the first run".
    groups = {g["group"]: g["items"] for g in needs_you([
        _n("tried", stage="fix_failed", verdicts=["reproduced_unfixed", "not_fixed"])])}
    [item] = groups["proof_failed"]
    assert item["action"] == "review_fix" and item["proof"] == "not_fixed"


def test_ready_for_fix_needs_a_unanimous_red_of_at_least_five():
    shapes = [
        _red("ok"),
        _n("four", frozen=True, red_runs=4, red_failures=4, red_verdict="reproduced"),
        _n("split", frozen=True, red_runs=5, red_failures=4, red_verdict="reproduced"),
        _n("flaky", frozen=True, red_runs=5, red_failures=5, red_verdict="not_reproduced"),
    ]
    groups = {g["group"]: [i["shape_id"] for i in g["items"]] for g in needs_you(shapes)}
    assert groups["ready_for_fix"] == ["ok"]
    assert groups["waiting_first_run"] == ["four", "split", "flaky"]


def test_null_referee_columns_never_count_as_unanimous_red():
    """A host that does not write red_runs / red_failures must not look ready: NULL is not 5."""
    shapes = [
        _n("null_both", frozen=True),
        _n("null_failures", frozen=True, red_runs=5, red_verdict="reproduced"),
        _n("null_runs", frozen=True, red_failures=5, red_verdict="reproduced"),
        _n("null_verdict", frozen=True, red_runs=5, red_failures=5),
        # Missing keys altogether, as on a shape no annotation touched.
        {"shape_id": "bare", "stage": "reproduced", "occurrences": 1, "last_seen": None},
    ]
    groups = needs_you(shapes)
    assert [g["group"] for g in groups] == ["waiting_first_run"]
    assert [i["shape_id"] for i in groups[0]["items"]] == [
        "null_both", "null_failures", "null_runs", "null_verdict", "bare"]
    assert groups[0]["items"][-1]["title"] == "bare"        # no summary: fall back to the id


def test_a_frozen_shape_does_not_ask_for_a_setting():
    groups = needs_you([_n("x", frozen=True, blocking=True)])
    assert [g["group"] for g in groups] == ["waiting_first_run"]


def test_headline_counts_proven_in_last_7_days_only():
    shapes = [
        _n("in", stage="fixed", confirmed_at="2026-11-28T08:00:00+00:00"),
        _n("edge", stage="fixed", confirmed_at="2026-11-23T12:00:00+00:00"),   # exactly 7d
        _n("old", stage="fixed", confirmed_at="2026-11-20T08:00:00+00:00"),
        _n("future", stage="fixed", confirmed_at="2026-12-02T08:00:00+00:00"),
        _n("naive", stage="fixed", confirmed_at="2026-11-29T08:00:00"),
        _n("zulu", stage="fixed", confirmed_at="2026-11-29T08:00:00Z"),
        _n("undated", stage="fixed"),
        _n("open", occurrences=3),
        _red("ready", occurrences=4),
    ]
    h = headline(shapes, now=NOW)
    assert h == {"need_you": 2, "proven_7d": 4, "people_open": 7}


def test_headline_on_an_empty_deployment():
    assert headline([], now=NOW) == {"need_you": 0, "proven_7d": 0, "people_open": 0}
