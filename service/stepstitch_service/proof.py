"""Whether a failure is proven, and since when: one rule for every place that says so.

A failure is every report with one structural fingerprint, the board's shape, keyed by
``shapes.shape_id``. It is proven once any ``confirmed_fixed`` verification of it exists,
whichever of its reports was verified (spec Decision 3). The leadership figures, the
reporter's status and the events feed all read proof through :func:`first_proofs`, so a
report can never read "fixed" in one place and "in progress" in another.

A verification belongs to a failure by two routes, and the earliest time wins:

- its own stored fingerprint, written when it was recorded. Retention deletes trace rows
  and keeps verification rows, so this is what keeps a proof after its trace is purged;
- its trace's fingerprint, written at ingest. That is how the board groups it, and it is
  the only route for older rows that stored no fingerprint of their own.

Each route reads one fingerprint that was stored with a row and never changes, so a new
report never moves an existing proof to another failure.
"""
from __future__ import annotations

import json
from typing import Any, Awaitable, Callable, Dict, Optional

from .report_status import as_utc
from .shapes import canonical_fingerprint, shape_id
from .verification.verdict import VERDICT_CONFIRMED_FIXED

FetchAll = Callable[..., Awaitable[Any]]

# The two grouped reads. Exact text matters: the hosted sample's read-only store answers
# these statements by their text.
PROOFS_BY_OWN_FINGERPRINT = (
    "SELECT fingerprint, MIN(created_at) FROM stepstitch_verifications "
    "WHERE verdict = ? AND fingerprint IS NOT NULL GROUP BY fingerprint")
PROOFS_THROUGH_TRACE = (
    "SELECT t.fingerprint, MIN(v.created_at) FROM stepstitch_verifications v "
    "JOIN stepstitch_traces t ON t.id = v.trace_id "
    "WHERE v.verdict = ? AND t.fingerprint IS NOT NULL GROUP BY t.fingerprint")


def failure_key(fingerprint: Any) -> Optional[str]:
    """The failure a stored fingerprint (JSON text or a dict) belongs to, as the board keys
    it; None when it is missing, unreadable or has no usable field (the board skips those)."""
    if fingerprint is None:
        return None
    try:
        loaded = json.loads(fingerprint) if isinstance(fingerprint, (str, bytes)) \
            else fingerprint
        canon = canonical_fingerprint(loaded if isinstance(loaded, dict) else None)
    except (TypeError, ValueError):
        return None
    if all(v is None for v in canon.values()):
        return None
    return shape_id(canon)


def _iso(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


async def first_proofs(fetchall: FetchAll) -> Dict[str, Any]:
    """Each proven failure's earliest confirmed verification, over the whole store.

    Returns ``{failure key: time}``, the time as ISO-8601 text as the store gave it.
    Times are compared parsed, never as text (SQLite stores them as text). A read that
    fails raises; the caller decides what an older store means."""
    earliest: Dict[str, Any] = {}
    for sql in (PROOFS_BY_OWN_FINGERPRINT, PROOFS_THROUGH_TRACE):
        for fp_text, first in await fetchall(sql, (VERDICT_CONFIRMED_FIXED,)) or []:
            key, when = failure_key(fp_text), as_utc(first)
            if key is None or when is None:
                continue
            held = as_utc(earliest.get(key))
            if held is None or when < held:
                earliest[key] = _iso(first)
    return earliest


__all__ = ["PROOFS_BY_OWN_FINGERPRINT", "PROOFS_THROUGH_TRACE", "failure_key",
           "first_proofs"]
