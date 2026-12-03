"""The console guide's state, derived from the store. Nothing here is stored.

Four steps: see the bug, run the checks, fix it, keep the proof. The first three are
read from what the host already recorded; the last is the client's (it is done when the
person downloads the proof, remembered in their browser).

Rows written by a host whose freeze glue predates the referee columns carry NULL for
``red_runs`` / ``red_failures`` / ``held_out_*``. NULL means "not frozen by the referee",
so it is never done and never an error.
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, List, Optional

from .demo_mode import DEMO_APP_ID

MIN_RED_RUNS = 5
STEP_IDS = ("bug", "run", "fix", "proof")


def _int(value: Any) -> Optional[int]:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


async def guide_state(
    *,
    fetchone: Callable[..., Awaitable[Any]],
    fetchall: Callable[..., Awaitable[Any]],
    demo: Optional[dict],
    repo_head: Optional[str],
) -> Dict[str, Any]:
    if not demo:
        return {"available": False}
    # ``trace_id`` names the demo trace, so the console can freeze and verify THAT one.
    app_id = demo.get("app_id", DEMO_APP_ID)

    trace = await fetchone(
        "SELECT id FROM stepstitch_traces WHERE app_id = ? ORDER BY created_at DESC LIMIT 1",
        (app_id,))
    trace_id = trace[0] if trace else None

    run_done, run_detail = False, ""
    fix_done, fix_detail = False, ""
    if trace_id is not None:
        frozen = await fetchone(
            "SELECT red_runs, red_failures, held_out_sha256 FROM stepstitch_frozen_repros "
            "WHERE trace_id = ?", (trace_id,))
        if frozen:
            runs, failures, held = _int(frozen[0]), _int(frozen[1]), frozen[2]
            if runs is not None and failures is not None and runs == failures \
                    and runs >= MIN_RED_RUNS and held:
                run_done = True
                run_detail = f"Failed {failures} of {runs}"
        rows = await fetchall(
            "SELECT verdict, fixed_commit, held_out_result, runs, runs_passed "
            "FROM stepstitch_verifications WHERE trace_id = ? ORDER BY created_at DESC",
            (trace_id,))
        for verdict, fixed_commit, held_result, runs, passed in rows or []:
            if (repo_head and fixed_commit == repo_head and verdict == "confirmed_fixed"
                    and held_result == "passed"):
                fix_done = True
                n, p = _int(runs), _int(passed)
                fix_detail = (f"Passed {p} of {n}. Hidden check passed."
                              if n is not None and p is not None
                              else "Hidden check passed.")
                break

    steps: List[Dict[str, Any]] = [
        {"id": "bug", "done": trace_id is not None,
         "detail": "The reported bug is loaded" if trace_id is not None else ""},
        {"id": "run", "done": run_done, "detail": run_detail},
        {"id": "fix", "done": fix_done, "detail": fix_detail},
        {"id": "proof", "done": False, "detail": ""},
    ]
    current = next((s["id"] for s in steps if not s["done"]), "proof")
    return {"available": True, "steps": steps, "current": current, "trace_id": trace_id}
