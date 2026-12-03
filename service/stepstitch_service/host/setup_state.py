"""The Setup page's four steps, derived from what the host actually holds. Nothing is stored.

``setup_state`` is pure over two query callables and the newest capture's readiness (computed
by the caller, which owns the stored reproduction config), so it is testable without a host.
Demo and console-sample traces never count as a capture: they are not the developer's app.
Nor does the synthetic report ``stepstitch init`` sends to prove the wiring: it is marked
(``metadata.sdk_build``, and its fixed explanation for profiles that drop that key).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from ..blockers import explain

EXCLUDED_APP_IDS = ("console-sample", "demo-bank")
# What `stepstitch init` stamps on its synthetic first report (cli.py:run_init). Kept in
# step by server/tests/test_setup_state.py.
INIT_SAMPLE_BUILD = "stepstitch-init-sample"
INIT_SAMPLE_EXPLANATION = "Synthetic first report from stepstitch init"
AUDIT_SCAN_LIMIT = 200


def capture_filter() -> Tuple[str, Tuple[Any, ...]]:
    """The WHERE clause (and its parameters) for "a report from the developer's own app".

    One place, so the step count and the newest capture the page tests cannot disagree.
    ``trace_metadata`` is JSON stored as TEXT on both stores, so LIKE is portable.
    """
    marks = ", ".join("?" for _ in EXCLUDED_APP_IDS)
    return (f"app_id NOT IN ({marks}) AND COALESCE(explanation, '') <> ? "
            "AND COALESCE(trace_metadata, '') NOT LIKE ?",
            EXCLUDED_APP_IDS + (INIT_SAMPLE_EXPLANATION, f"%{INIT_SAMPLE_BUILD}%"))


def _ago(value: Any, now: Optional[datetime] = None) -> str:
    """'3 minutes ago' for a datetime or ISO string; '' when it cannot be read."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return ""
    if not isinstance(value, datetime):
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    seconds = int(((now or datetime.now(timezone.utc)) - value).total_seconds())
    if seconds < 60:
        return "just now"
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            n = seconds // size
            return f"{n} {unit}{'' if n == 1 else 's'} ago"
    return ""


def _blocking(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [i for i in items if i.get("blocking") and not i.get("ready")]


async def setup_state(
    *,
    fetchone: Callable[..., Awaitable[Any]],
    fetchall: Callable[..., Awaitable[Any]],
    readiness_of_newest: Optional[List[Dict[str, Any]]],
    footsteps_of_newest: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    where, params = capture_filter()
    row = await fetchone(
        f"SELECT count(*), max(created_at) FROM stepstitch_traces WHERE {where}", params)
    count = int(row[0]) if row and row[0] else 0
    captured = count > 0

    if captured:
        when = _ago(row[1])
        noun = "report" if count == 1 else "reports"
        capture_detail = f"{count} {noun} received" + (f", last {when}" if when else "")
    else:
        capture_detail = "Nothing captured yet"

    tests_done, tests_detail = False, "Capture a failure first"
    if captured and readiness_of_newest is not None:
        blockers = _blocking(readiness_of_newest)
        if blockers:
            tests_detail = explain(blockers[0], footsteps_of_newest or [])["sentence"]
        else:
            tests_done, tests_detail = True, "The newest failure is ready to run"

    ci_row = await fetchone(
        "SELECT 1 FROM stepstitch_verifications WHERE evidence_grade = ? LIMIT 1", ("asserted",))
    ci_done = ci_row is not None

    agent_done = False
    # Only live agents count: a revoked token can no longer read anything.
    agents = await fetchall(
        "SELECT id FROM stepstitch_agents WHERE scope = ? AND revoked = ?", ("repros", False))
    ids = {str(a[0]) for a in agents or []}
    if ids:
        events = await fetchall(
            "SELECT detail FROM stepstitch_audit WHERE action = ? "
            f"ORDER BY created_at DESC LIMIT {AUDIT_SCAN_LIMIT}", ("stepstitch.agent_access",))
        for (detail,) in events or []:
            try:
                parsed = json.loads(detail) if isinstance(detail, str) else (detail or {})
            except ValueError:
                continue
            if isinstance(parsed, dict) and str(parsed.get("agent_id")) in ids:
                agent_done = True
                break

    steps = [
        {"id": "capture", "done": captured, "detail": capture_detail},
        {"id": "tests", "done": tests_done, "detail": tests_detail},
        {"id": "ci", "done": ci_done,
         "detail": "A CI report has arrived" if ci_done else "No CI report yet"},
        {"id": "agent", "done": agent_done,
         "detail": "An agent has read evidence" if agent_done
         else "No agent has read evidence yet"},
    ]
    return {"done": sum(1 for s in steps if s["done"]), "steps": steps}
