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
    assert h["proven_first_7d"] is None and h["median_report_to_proven_hours"] is None
    assert {k: h[k] for k in ("need_you", "proven_7d", "people_open")} == {
        "need_you": 2, "proven_7d": 4, "people_open": 7}


def test_headline_on_an_empty_deployment():
    assert headline([], now=NOW) == {
        "need_you": 0, "proven_7d": 0, "people_open": 0,
        "claimed_unproven": 0, "proven_first_7d": None, "median_report_to_proven_hours": None}


# ---- time to a proven fix, claimed versus proven, counts by app --------------------------
# Window figures come from "failures" read over the WHOLE store (not the page of shapes):
# {first_seen, last_seen, occurrences, first_confirmed_at, apps}. ``covered_since`` is the
# oldest stored report; a figure whose span starts before it cannot be backed and is None.
from stepstitch_service.metrics import leadership  # noqa: E402

COVER = "2026-01-01T00:00:00+00:00"          # a store old enough for every window below


def _f(first, proven=None, *, last=None, occurrences=1, apps=()):
    return {"first_seen": first, "last_seen": last or first, "occurrences": occurrences,
            "first_confirmed_at": proven,
            "apps": [{"id": a, "name": a.title(), "count": n} for a, n in apps]}


def _p(sid, first, proven=None, *, claimed=False, stage=None, confirmed_at=None):
    """A page-level shape for the claimed count and the proven_7d line."""
    return {"shape_id": sid, "plain_summary": sid, "occurrences": 1, "first_seen": first,
            "stage": stage or ("fixed" if proven else "reproduced"),
            "first_confirmed_at": proven, "confirmed_at": confirmed_at or proven,
            "claimed": claimed}


def test_median_report_to_proven_uses_first_report_and_first_confirmation():
    failures = [
        _f("2026-11-28T00:00:00+00:00", "2026-11-28T02:00:00+00:00"),    # 2h
        _f("2026-11-27T00:00:00+00:00", "2026-11-27T10:00:00+00:00"),    # 10h
        _f("2026-11-26T00:00:00+00:00", "2026-11-26T05:00:00+00:00"),    # 5h
        _f("2026-11-25T00:00:00+00:00", "2026-11-25T08:00:00+00:00"),    # 8h
    ]
    h = headline([], now=NOW, failures=failures, covered_since=COVER)
    assert h["median_report_to_proven_hours"] == 6.5 and h["proven_first_7d"] == 4
    lead = leadership(failures, now=NOW, covered_since=COVER)
    assert lead["median_report_to_proven_hours"] == 6.5


def test_no_proven_fix_gives_null_not_zero():
    failures = [_f("2026-11-28T00:00:00+00:00")]
    h = headline([], now=NOW, failures=failures, covered_since=COVER)
    assert h["median_report_to_proven_hours"] is None and h["proven_first_7d"] == 0
    lead = leadership(failures, now=NOW, covered_since=COVER)
    assert lead["median_report_to_proven_hours"] is None
    assert lead["previous_median_report_to_proven_hours"] is None
    assert lead["reports_fixed"] == 0 and lead["came_back"] == 0


def test_headline_median_describes_exactly_the_failures_first_proven_in_7_days():
    failures = [
        _f("2026-11-28T00:00:00+00:00", "2026-11-28T04:00:00+00:00"),    # in: 4h
        _f("2026-11-01T00:00:00+00:00", "2026-11-02T00:00:00+00:00"),    # first proof long ago
    ]
    # The second was proven again this week (a newer confirmation, not its first): proven_7d's
    # shape line counts it, proven_first_7d and the median do not.
    shapes = [_p("a", failures[0]["first_seen"], failures[0]["first_confirmed_at"]),
              _p("b", failures[1]["first_seen"], failures[1]["first_confirmed_at"],
                 confirmed_at="2026-11-29T00:00:00+00:00")]
    h = headline(shapes, now=NOW, failures=failures, covered_since=COVER)
    assert h["proven_7d"] == 2
    assert h["proven_first_7d"] == 1 and h["median_report_to_proven_hours"] == 4.0


def test_claimed_unproven_counts_only_open_failures_with_a_claimed_link():
    shapes = [
        _p("claimed", "2026-11-28T00:00:00+00:00", claimed=True),
        _p("plain", "2026-11-28T00:00:00+00:00"),
        _p("proved", "2026-11-28T00:00:00+00:00", "2026-11-28T03:00:00+00:00", claimed=True),
        # Open again but a confirmed verification exists: not "claimed, unproven" either.
        _p("back", "2026-11-20T00:00:00+00:00", "2026-11-21T00:00:00+00:00", claimed=True,
           stage="reproduced"),
    ]
    assert headline(shapes, now=NOW)["claimed_unproven"] == 1


def test_weeks_series_buckets_by_the_injected_clock_and_has_no_claimed_series():
    # NOW is Monday 2026-11-30 12:00 UTC. Weeks start on Monday 00:00 UTC.
    failures = [
        _f("2026-11-30T01:00:00+00:00", "2026-11-30T09:00:00+00:00"),       # this week
        _f("2026-11-24T01:00:00+00:00", "2026-11-25T09:00:00+00:00"),       # 11-23 week
        _f("2026-11-23T00:00:00+00:00", "2026-11-23T00:00:00+00:00"),       # boundary: in
        _f("2026-09-01T00:00:00+00:00", "2026-09-02T00:00:00+00:00"),       # outside 4w
        _f("2026-12-05T00:00:00+00:00", "2026-12-06T00:00:00+00:00"),       # after now: nowhere
    ]
    lead = leadership(failures, now=NOW, weeks=4, covered_since=COVER)
    assert lead["weeks"] == [
        {"start": "2026-11-09", "proven": 0}, {"start": "2026-11-16", "proven": 0},
        {"start": "2026-11-23", "proven": 2}, {"start": "2026-11-30", "proven": 1}]


def test_one_window_for_every_figure():
    # weeks=2 at Monday 2026-11-30: the window is [2026-11-23 00:00, now]; the one before it
    # is [2026-11-09, 2026-11-23).
    just_before = _f("2026-11-22T00:00:00+00:00", "2026-11-22T23:59:00+00:00",
                     occurrences=5, apps=[("web", 5)], last="2026-11-25T00:00:00+00:00")
    just_after = _f("2026-11-23T00:00:00+00:00", "2026-11-23T00:01:00+00:00",
                    occurrences=3, apps=[("web", 3)], last="2026-11-25T00:00:00+00:00")
    out = leadership([just_before], now=NOW, weeks=2, covered_since=COVER)
    assert out["reports_fixed"] == 0 and out["came_back"] == 0
    assert out["median_report_to_proven_hours"] is None
    assert [w["proven"] for w in out["weeks"]] == [0, 0]
    assert out["by_app"] == [{"id": "web", "name": "Web", "open": 5, "proven": 0}]
    assert out["previous_median_report_to_proven_hours"] == 24.0
    inn = leadership([just_after], now=NOW, weeks=2, covered_since=COVER)
    assert inn["reports_fixed"] == 3 and inn["came_back"] == 1
    assert inn["median_report_to_proven_hours"] == 0.0
    assert [w["proven"] for w in inn["weeks"]] == [1, 0]
    assert inn["by_app"][0]["proven"] == 3
    assert inn["previous_median_report_to_proven_hours"] is None


def test_by_app_counts_reports_and_uses_app_names():
    failures = [
        _f("2026-11-28T00:00:00+00:00", occurrences=3, apps=[("web", 2), ("mobile", 1)]),
        _f("2026-11-28T00:00:00+00:00", "2026-11-28T04:00:00+00:00", occurrences=4,
           apps=[("web", 4)]),
        _f("2026-11-28T00:00:00+00:00", occurrences=9),
    ]
    assert leadership(failures, now=NOW, covered_since=COVER)["by_app"] == [
        {"id": "web", "name": "Web", "open": 2, "proven": 4},
        {"id": "mobile", "name": "Mobile", "open": 1, "proven": 0}]


def test_a_store_that_starts_mid_window_measures_from_where_its_data_starts():
    # Data starts 2026-11-20 (Friday); the requested window starts Monday 2026-11-09.
    cover = "2026-11-20T00:00:00+00:00"
    failures = [_f("2026-11-21T00:00:00+00:00", "2026-11-22T00:00:00+00:00", occurrences=2,
                   apps=[("web", 2)]),
                _f("2026-11-27T00:00:00+00:00", "2026-11-28T00:00:00+00:00"),
                # Proven before the data starts (its trace was purged): outside the window.
                _f("2026-11-10T00:00:00+00:00", "2026-11-11T00:00:00+00:00", occurrences=9)]
    lead = leadership(failures, now=NOW, weeks=4, covered_since=cover)
    assert lead["covered_since"] == cover and lead["window_start"] == cover
    # A week that ends at or before the data has none; the week holding its start is real.
    assert [w["proven"] for w in lead["weeks"]] == [None, 1, 1, 0]
    assert lead["median_report_to_proven_hours"] == 24.0
    assert lead["reports_fixed"] == 3 and lead["came_back"] == 0
    assert lead["by_app"] == [{"id": "web", "name": "Web", "open": 0, "proven": 2}]
    assert lead["previous_median_report_to_proven_hours"] is None
    # A fully covered window behaves as before: requested and effective starts agree.
    full = leadership(failures, now=NOW, weeks=4, covered_since=COVER)
    assert full["window_start"] == "2026-11-09T00:00:00+00:00"
    assert [w["proven"] for w in full["weeks"]] == [1, 1, 1, 0]
    # The headline's 7 days run from the data when it starts later than they do.
    h = headline([], now=NOW, failures=failures, covered_since=cover)
    assert h["proven_first_7d"] == 1 and h["median_report_to_proven_hours"] == 24.0
    h = headline([], now=NOW, failures=failures, covered_since="2026-11-29T00:00:00+00:00")
    assert h["proven_first_7d"] == 0 and h["median_report_to_proven_hours"] is None
    # No stored reports at all: nothing is known.
    empty = leadership([], now=NOW, covered_since=None)
    assert empty["covered_since"] is None and empty["window_start"] is None
    assert empty["by_app"] == [] and empty["reports_fixed"] is None
    assert empty["came_back"] is None and empty["median_report_to_proven_hours"] is None
    assert all(w["proven"] is None for w in empty["weeks"])
    assert headline([], now=NOW, failures=[], covered_since=None)["proven_first_7d"] is None


def test_previous_window_median_is_null_when_empty_or_unbacked():
    failures = [_f("2026-11-28T00:00:00+00:00", "2026-11-28T04:00:00+00:00")]
    lead = leadership(failures, now=NOW, weeks=2, covered_since=COVER)
    assert lead["median_report_to_proven_hours"] == 4.0
    assert lead["previous_median_report_to_proven_hours"] is None
    failures.append(_f("2026-11-10T00:00:00+00:00", "2026-11-10T09:00:00+00:00"))
    lead = leadership(failures, now=NOW, weeks=2, covered_since=COVER)
    assert lead["previous_median_report_to_proven_hours"] == 9.0
    # The previous window starts 2026-11-09; a store that starts 11-15 cannot back it.
    lead = leadership(failures, now=NOW, weeks=2, covered_since="2026-11-15T00:00:00+00:00")
    assert lead["previous_median_report_to_proven_hours"] is None


def test_came_back_means_reported_again_after_a_proven_fix_nothing_more():
    failures = [
        _f("2026-11-28T00:00:00+00:00", "2026-11-28T04:00:00+00:00", occurrences=3,
           last="2026-11-29T00:00:00+00:00"),                  # reported after the proof
        _f("2026-11-28T00:00:00+00:00", "2026-11-29T04:00:00+00:00", occurrences=2),
        _f("2026-01-05T00:00:00+00:00", "2026-01-06T04:00:00+00:00", occurrences=7,
           last="2026-02-01T00:00:00+00:00"),                  # proven before the window
        _f("2026-11-28T00:00:00+00:00", None, last="2026-11-29T00:00:00+00:00"),   # never proven
    ]
    lead = leadership(failures, now=NOW, weeks=4, covered_since=COVER)
    assert lead["reports_fixed"] == 5 and lead["came_back"] == 1
    assert not any("regress" in key for key in lead)


def test_a_proof_earlier_than_the_first_stored_report_is_skipped():
    failures = [_f("2026-11-28T10:00:00+00:00", "2026-11-28T09:00:00+00:00"),
                _f("2026-11-28T00:00:00+00:00", "2026-11-28T06:00:00+00:00")]
    h = headline([], now=NOW, failures=failures, covered_since=COVER)
    assert h["median_report_to_proven_hours"] == 6.0


def test_mixed_naive_and_aware_times_in_one_median():
    failures = [
        _f("2026-11-28T00:00:00", "2026-11-28T02:00:00+00:00"),            # naive = UTC: 2h
        _f("2026-11-28T00:00:00Z", "2026-11-28T10:00:00"),                 # 10h
        # 03:00+02:00 is 01:00 UTC; proof 05:00+02:00 is 03:00 UTC: 2h, not 2h by accident of
        # string order.
        _f("2026-11-28T03:00:00+02:00", "2026-11-28T05:00:00+02:00"),
        _f(datetime(2026, 11, 28, 0, 0, tzinfo=timezone.utc),
           datetime(2026, 11, 28, 6, 0, tzinfo=timezone.utc)),            # datetimes: 6h
    ]
    h = headline([], now=NOW, failures=failures, covered_since=COVER)
    assert h["median_report_to_proven_hours"] == 4.0                       # median(2,2,6,10)


def test_waiting_since_never_precedes_the_first_report():
    first = "2026-11-28T10:00:00+00:00"
    base = {"first_seen": first}
    shapes = [
        {**_red("ready"), **base, "frozen_at": "2026-11-29T00:00:00+00:00"},
        {**_red("early"), **base, "frozen_at": "2026-11-01T00:00:00+00:00"},
        {**_n("bad", verdicts=["not_fixed"]), **base,
         "failed_proof_at": "2026-11-29T05:00:00+00:00"},
        {**_n("wait"), **base},
        {**_n("nodata"), "first_seen": None},
    ]
    got = {i["shape_id"]: i["waiting_since"] for g in needs_you(shapes) for i in g["items"]}
    assert got == {"ready": "2026-11-29T00:00:00+00:00", "early": first,
                   "bad": "2026-11-29T05:00:00+00:00", "wait": first, "nodata": None}


def test_newest_link_is_passed_through_only_in_the_expected_shape():
    link = {"kind": "ticket", "label": "T-1", "url": "https://x.example/1", "status": "open",
            "extra": "dropped"}
    shapes = [{**_n("a"), "newest_link": link, "apps": [{"id": "web", "name": "Web", "count": 2}]},
              _n("b")]
    items = {i["shape_id"]: i for g in needs_you(shapes) for i in g["items"]}
    assert items["a"]["newest_link"] == {k: link[k] for k in ("kind", "label", "url", "status")}
    assert items["b"]["newest_link"] is None
    assert items["a"]["apps"] == [{"id": "web", "name": "Web", "count": 2}]
    assert items["b"]["apps"] == []


def test_headline_takes_a_whole_store_claimed_count_over_the_pages():
    shapes = [_p("claimed", "2026-11-28T00:00:00+00:00", claimed=True)]
    assert headline(shapes, now=NOW)["claimed_unproven"] == 1            # the page, when alone
    assert headline(shapes, now=NOW, claimed_unproven=5)["claimed_unproven"] == 5
    assert headline(shapes, now=NOW, claimed_unproven=None)["claimed_unproven"] is None
