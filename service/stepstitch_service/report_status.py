"""The one word a reporter can be shown about their report.

Deliberately coarse: three states, derived only from evidence already on file, never from
report text. ``received`` is the floor; progress has to be positively recorded. A frozen row
whose referee columns are NULL (a host that never wrote them, or a row frozen before they
existed) is not progress on its own.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

RECEIVED = "received"
IN_PROGRESS = "in_progress"
FIXED = "fixed"
STATUSES = (RECEIVED, IN_PROGRESS, FIXED)

# The verdict string StepStitch records for a fix it proved.
_PROVEN = "confirmed_fixed"


def report_status(
    *,
    frozen: Optional[Dict[str, Any]],
    verifications: List[Dict[str, Any]],
    links: List[Dict[str, Any]],
    failure_proven: bool = False,
) -> str:
    """``fixed`` on a proven fix of this report, or of any report of the same failure
    (``failure_proven``, judged by ``proof.first_proofs``); ``in_progress`` on a measured
    red run, any link, or any verification; otherwise ``received``."""
    if failure_proven or any(v.get("verdict") == _PROVEN for v in verifications):
        return FIXED
    if (frozen or {}).get("red_verdict") == "reproduced" or links or verifications:
        return IN_PROGRESS
    return RECEIVED


def as_utc(value: Any) -> Optional[datetime]:
    """A stored timestamp (datetime on Postgres, text on SQLite) as an aware UTC datetime,
    or None when absent or unreadable."""
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(
        timezone.utc)


def newest(values: Iterable[Any]) -> Optional[str]:
    """The latest of several stored timestamps, as an ISO-8601 string; None if none parse."""
    parsed = [d for d in (as_utc(v) for v in values) if d is not None]
    return max(parsed).isoformat() if parsed else None
