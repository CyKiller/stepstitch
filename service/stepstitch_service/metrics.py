"""Overview metrics — the numbers the console's landing screen is built from.

Everything here is derived from data the API already returns (``GET /shapes`` plus the counts on
``/admin/status``). No new endpoint, no new column: a shape already carries its stage, how many
people hit it, when it first and last appeared, and whether it matches a fix you shipped before.

The point of putting it here rather than in the page's JavaScript is that a dashboard which
quietly computes the wrong number is worse than no dashboard. These are pure functions over
plain dicts, so every figure on screen is covered by a test instead of by eyeballing a chart.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence

FIXED = "fixed"


def _day(iso: Optional[str]) -> str:
    """The date part of an ISO timestamp. Bucketing by day is the honest resolution here —
    finer than that and the line is noise, coarser and a spike disappears."""
    return str(iso or "")[:10]


def open_shapes(shapes: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [s for s in shapes if s.get("stage") != FIXED]


def people_affected(shapes: Iterable[Dict[str, Any]]) -> int:
    """Occurrences are traces, and each trace is one person's report."""
    return sum(int(s.get("occurrences") or 0) for s in shapes)


def repeat_rate(shapes: Sequence[Dict[str, Any]]) -> float:
    """Share of failures that match something already fixed — "how often are we re-breaking
    the same thing?". Returns 0.0 rather than dividing by zero on an empty deployment."""
    if not shapes:
        return 0.0
    repeats = sum(1 for s in shapes if s.get("prior_fixes"))
    return round(repeats / len(shapes) * 100, 1)


def daily_series(shapes: Sequence[Dict[str, Any]], days: Sequence[str]) -> List[int]:
    """New failures per day, over an explicit list of dates.

    The caller supplies the date axis so a day on which nothing broke still renders as a zero —
    if we only counted days that appear in the data, a quiet week would silently compress the
    chart and make things look busier than they were.
    """
    counts = Counter(_day(s.get("first_seen")) for s in shapes)
    return [counts.get(d, 0) for d in days]


def people_series(shapes: Sequence[Dict[str, Any]], days: Sequence[str]) -> List[int]:
    """People affected per day, over an explicit list of dates.

    This is the number the overview chart plots, and it is deliberately not
    :func:`daily_series`. That one counts a shape once, on the day it first appeared — so a
    real deployment with six distinct failures over a month draws six isolated spikes and a
    flat line, which reads as "nothing is happening" when in fact eighty-odd people hit
    those failures. Summing each shape's ``daily`` tally instead gives a continuous series
    at the resolution the data actually has.

    Same explicit-axis contract as :func:`daily_series`: a day nobody reported is a zero,
    not a gap, so a quiet week cannot compress the chart into looking busy.
    """
    return [
        sum(int((s.get("daily") or {}).get(d, 0)) for s in shapes)
        for d in days
    ]


def stage_breakdown(
    shapes: Sequence[Dict[str, Any]], order: Sequence[str]
) -> List[Dict[str, Any]]:
    """Count per stage, in the given order, skipping stages with nothing in them."""
    counts = Counter(s.get("stage") for s in shapes)
    return [{"stage": st, "count": counts[st]} for st in order if counts.get(st)]


def worst_hit_pages(
    shapes: Sequence[Dict[str, Any]], limit: int = 5
) -> List[Dict[str, Any]]:
    """Routes ranked by how many people they cost, not by how many distinct failures they have.

    One page with a single bug that hit 300 people matters more than a page with six bugs that
    hit one person each, and ranking by failure count would invert that.
    """
    totals: Counter = Counter()
    for s in shapes:
        route = (s.get("fingerprint") or {}).get("route")
        if route:
            totals[route] += int(s.get("occurrences") or 0)
    # Ties broken by route so the order never shuffles between identical requests.
    ranked = sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))
    return [{"route": r, "people": n} for r, n in ranked[:limit]]


def summary(
    shapes: Sequence[Dict[str, Any]], days: Sequence[str], stage_order: Sequence[str]
) -> Dict[str, Any]:
    """Everything the overview needs, in one pass.

    ``days`` is the date axis the caller wants drawn, oldest first. Both series are keyed to
    it, so they line up on the same x-positions without the consumer re-deriving anything.
    """
    opened = open_shapes(shapes)
    return {
        "open": len(opened),
        "people_affected": people_affected(opened),
        "fixed": sum(1 for s in shapes if s.get("stage") == FIXED),
        "repeat_rate": repeat_rate(shapes),
        "days": list(days),
        # What the chart draws: people affected per day, a real curve.
        "series": people_series(shapes, days),
        # Kept alongside it: new distinct failures per day. Useful as a figure, useless as
        # this chart — see people_series for why.
        "new_shapes_series": daily_series(shapes, days),
        "stages": stage_breakdown(opened, stage_order),
        "pages": worst_hit_pages(opened),
        "total": len(shapes),
    }

# ---- "Needs you" -------------------------------------------------------------------------
# The overview groups every open failure by the next thing a person has to do. The router
# annotates each shape (additive keys, see ``list_shapes``) with what this module needs:
#
#   frozen              a reproduction was frozen for one of the shape's traces
#   red_runs            how many times the freeze ran the test (NULL on hosts that never write it)
#   red_failures        how many of those runs failed (NULL likewise)
#   red_verdict         what the freeze observed: "reproduced" when the failure was present
#   held_out_failed     a verification's hidden (held-out) check failed
#   readiness_blocking  the compiled test has a setting it cannot run without
#   confirmed_at        when the shape's newest confirmed fix was recorded
#
# Any of them may be missing; a missing key reads as "not known", which never promotes a shape.

GROUP_PROOF_FAILED = "proof_failed"
GROUP_READY_FOR_FIX = "ready_for_fix"
GROUP_NEEDS_SETTING = "needs_setting"
GROUP_WAITING_FIRST_RUN = "waiting_first_run"
GROUP_ORDER = (GROUP_PROOF_FAILED, GROUP_READY_FOR_FIX, GROUP_NEEDS_SETTING,
               GROUP_WAITING_FIRST_RUN)

# The machine key on each item. The console maps it to the same next action the failure page
# shows as its primary one; StepStitch itself dispatches nothing.
ACTION_REVIEW_FIX = "review_fix"          # a fix was attempted and failed its proof: look at it
ACTION_COPY_FOR_AGENT = "copy_for_agent"  # reproduction is proven: copy what an agent may see
ACTION_ADD_SETTING = "add_setting"        # one setting blocks the test: add it inline
ACTION_RUN_TEST = "run_test"              # nothing has run yet: run the test
GROUP_ACTION = {
    GROUP_PROOF_FAILED: ACTION_REVIEW_FIX,
    GROUP_READY_FOR_FIX: ACTION_COPY_FOR_AGENT,
    GROUP_NEEDS_SETTING: ACTION_ADD_SETTING,
    GROUP_WAITING_FIRST_RUN: ACTION_RUN_TEST,
}

# A frozen reproduction is ready for an agent only when it failed on every one of at least this
# many runs. Mirrors ``host.guide.MIN_RED_RUNS``; that module is host code, so it is not imported.
MIN_UNANIMOUS_RED_RUNS = 5

# Verdicts that mean "a fix was tried and its proof did not hold". ``held_out_failed`` is the
# hidden check's own verdict; ``tests_modified`` is the CI referee catching a fix that touched
# the tests that judge it; ``not_fixed`` is a fix that was tried while the test still failed,
# the plainest failed fix of all. ``repro_mismatch`` (CI ran another spec) and
# ``unverified_template`` (an old workflow) say nothing about the fix either way, so they are
# deliberately not here. Ordered, so a row names the most telling one.
PROOF_FAILED_ORDER = ("held_out_failed", "tests_modified", "not_fixed")
PROOF_FAILED_VERDICTS = frozenset(PROOF_FAILED_ORDER)

PROVEN_WINDOW = timedelta(days=7)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _proof_failed(shape: Dict[str, Any]) -> bool:
    return _proof_reason(shape) is not None


def _proof_reason(shape: Dict[str, Any]) -> Optional[str]:
    """Why the fix's proof did not hold, as the verdict that says so, or None."""
    if shape.get("held_out_failed"):
        return "held_out_failed"
    verdicts = set(shape.get("verdicts") or ())
    return next((v for v in PROOF_FAILED_ORDER if v in verdicts), None)


def _unanimous_red(shape: Dict[str, Any]) -> bool:
    """Frozen, and red on every one of at least five runs. NULL is not a number: a host that
    does not write the referee columns never makes a shape look ready for an agent."""
    runs: Any = shape.get("red_runs")
    failures: Any = shape.get("red_failures")
    if not (shape.get("frozen") and _is_int(runs) and _is_int(failures)):
        return False
    return bool(runs >= MIN_UNANIMOUS_RED_RUNS and runs == failures
                and shape.get("red_verdict") == "reproduced")


def _group_of(shape: Dict[str, Any]) -> str:
    if _proof_failed(shape):
        return GROUP_PROOF_FAILED
    if _unanimous_red(shape):
        return GROUP_READY_FOR_FIX
    if not shape.get("frozen") and shape.get("readiness_blocking"):
        return GROUP_NEEDS_SETTING
    return GROUP_WAITING_FIRST_RUN


def needs_you(shapes: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Open failures grouped by their next action, in the fixed order of ``GROUP_ORDER``.

    Fixed shapes are not here. Groups with nothing in them are dropped. Within a group the
    shapes keep the order they came in (most recently active first, from the router).
    Each item is ``{shape_id, title, people, last_seen, action}`` plus the facts behind its
    one-line reason, so a client never reads each row's execution to explain it:
    ``stage``, ``red_runs``/``red_failures`` (None when not measured), ``held_out_check``
    (``armed``, ``not_applicable`` or None), ``proof`` (the verdict that sank a fix, or None)
    and ``blocker`` (``{sentence, field, names}`` for the first missing setting, or None).
    """
    buckets: Dict[str, List[Dict[str, Any]]] = {g: [] for g in GROUP_ORDER}
    for shape in open_shapes(shapes):
        group = _group_of(shape)
        buckets[group].append({
            "shape_id": shape.get("shape_id"),
            "title": shape.get("plain_summary") or str(shape.get("shape_id") or ""),
            "people": int(shape.get("occurrences") or 0),
            "last_seen": shape.get("last_seen"),
            "action": GROUP_ACTION[group],
            "stage": shape.get("stage"),
            "route": (shape.get("fingerprint") or {}).get("route"),
            "red_runs": shape.get("red_runs") if _is_int(shape.get("red_runs")) else None,
            "red_failures": (shape.get("red_failures")
                             if _is_int(shape.get("red_failures")) else None),
            "red_verdict": shape.get("red_verdict"),
            "held_out_check": shape.get("held_out_check"),
            "proof": _proof_reason(shape),
            "blocker": shape.get("blocker") if isinstance(shape.get("blocker"), dict) else None,
        })
    return [{"group": g, "items": buckets[g]} for g in GROUP_ORDER if buckets[g]]


def _as_utc(value: Any) -> Optional[datetime]:
    """An ISO string or datetime as an aware UTC datetime; a naive one is taken as UTC."""
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def headline(shapes: Sequence[Dict[str, Any]], *, now: datetime) -> Dict[str, int]:
    """The three numbers on the overview's header line.

    ``need_you``    open failures waiting on a person (every item in :func:`needs_you`)
    ``proven_7d``   shapes whose fix was confirmed in the 7 days up to ``now`` (inclusive)
    ``people_open`` people affected by open failures

    ``now`` is passed in, never read here, so the router's injectable clock decides it.
    """
    upto = _as_utc(now) or datetime.now(timezone.utc)
    since = upto - PROVEN_WINDOW
    proven = 0
    for shape in shapes:
        if shape.get("stage") != FIXED:
            continue
        when = _as_utc(shape.get("confirmed_at")) if shape.get("confirmed_at") else None
        if when is not None and since <= when <= upto:
            proven += 1
    opened = open_shapes(shapes)
    return {
        "need_you": sum(len(g["items"]) for g in needs_you(shapes)),
        "proven_7d": proven,
        "people_open": people_affected(opened),
    }


__all__ = [
    "open_shapes", "people_affected", "repeat_rate", "daily_series", "people_series",
    "stage_breakdown", "worst_hit_pages", "summary", "needs_you", "headline",
    "GROUP_ORDER", "GROUP_ACTION",
]
