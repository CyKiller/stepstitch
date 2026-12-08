"""An events feed: what changed, for outside tools that poll.

Nothing here is pushed anywhere. A tool calls ``GET /events`` with the cursor it was given
last time and learns which reports arrived, which were reproduced, which fixes were claimed,
proved or failed their proof, and which links moved. An event names the trace and the app and
says what happened; it never carries report text, link labels or URLs, or a summary.

Every event is derived from a row that already exists, so there is no events table to
migrate or to purge. The ordering key is ``(at, id)``; ``id`` is ``"<type>:<row id>"`` and is
unique and stable, so two events in the same second are told apart and resume exactly.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence, Tuple

from .metrics import PROOF_FAILED_ORDER
from .report_status import as_utc
from .shapes import STAGE_FIX_FAILED, STAGE_FIXED, STAGE_REPRODUCED, STAGE_UNTRIAGED
from .verification.verdict import CONFIRMED_VERDICTS

REPORT_RECEIVED = "report.received"
TEST_FAILED_AS_REPORTED = "test.failed_as_reported"
FIX_CLAIMED = "fix.claimed"
FIX_VERIFIED = "fix.verified"
FIX_FAILED_PROOF = "fix.failed_proof"
LINK_UPDATED = "link.updated"

EVENT_TYPES = (REPORT_RECEIVED, TEST_FAILED_AS_REPORTED, FIX_CLAIMED, FIX_VERIFIED,
               FIX_FAILED_PROOF, LINK_UPDATED)

# The stage each event type leaves a report in, in the same vocabulary as the shape board.
# A fixed map, not a per-trace computation. A link update says nothing about the stage.
STAGE_OF = {
    REPORT_RECEIVED: STAGE_UNTRIAGED,
    TEST_FAILED_AS_REPORTED: STAGE_REPRODUCED,
    FIX_CLAIMED: STAGE_REPRODUCED,       # claimed, not yet proved
    FIX_VERIFIED: STAGE_FIXED,
    FIX_FAILED_PROOF: STAGE_FIX_FAILED,
    LINK_UPDATED: None,
}

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
REPRODUCED = "reproduced"
CLAIMED_STATUS = "claimed_fixed"

FetchAll = Callable[..., Awaitable[Any]]
Order = Tuple[datetime, str]


class CursorError(ValueError):
    """The cursor is not one this feed issued."""


# The cursor is the last event's time and id in plain text, never encoded. Agents read this
# feed through the outbound guard, whose high-entropy rule redacts an encoded blob (it cannot
# tell a base64 cursor from a base64 secret), so an encoded cursor came back unusable. In
# plain text the guard reads the same time and id that the page already shows in ``at`` and
# ``id``, and judges them the same way: the cursor carries nothing the page does not, and
# the guard needs no exception for it. ``Z`` and ``~`` keep it safe in a query string as is.
_CURSOR_SEP = "~"


def encode_cursor(at: datetime, event_id: str) -> str:
    stamp = at.astimezone(timezone.utc).isoformat(timespec="microseconds")
    return f"{stamp.replace('+00:00', 'Z')}{_CURSOR_SEP}{event_id}"


def decode_cursor(cursor: str) -> Order:
    stamp, sep, event_id = cursor.partition(_CURSOR_SEP)
    try:
        at = as_utc(stamp) if sep else None
    except (ValueError, OverflowError):   # e.g. year 1 with a positive offset
        at = None
    if at is not None:
        try:
            at - timedelta(seconds=1)     # the read bound is one second early; refuse a time
        except OverflowError:             # too close to the start of time to subtract from
            at = None
    if at is None or not event_id:
        raise CursorError("after is not a cursor this feed gave out")
    return at, event_id


def _event(kind: str, row_id: str, at: datetime, trace_id: str, app_id: Any,
           **extra: Any) -> Dict[str, Any]:
    return {"id": f"{kind}:{row_id}", "type": kind, "at": at.isoformat(),
            "trace_id": str(trace_id), "app_id": None if app_id is None else str(app_id),
            "stage": STAGE_OF[kind], **extra}


def _from_trace(row: Sequence[Any]) -> List[Dict[str, Any]]:
    at = as_utc(row[3])
    return [_event(REPORT_RECEIVED, str(row[0]), at, row[0], row[2])] if at else []


def _from_frozen(row: Sequence[Any]) -> List[Dict[str, Any]]:
    at = as_utc(row[3])
    return [_event(TEST_FAILED_AS_REPORTED, str(row[0]), at, row[0], row[2])] if at else []


def _from_verification(row: Sequence[Any]) -> List[Dict[str, Any]]:
    at = as_utc(row[3])
    if at is None:
        return []
    kind = FIX_VERIFIED if row[2] in CONFIRMED_VERDICTS else FIX_FAILED_PROOF
    return [_event(kind, str(row[0]), at, row[1], row[4])]


def _from_link(row: Sequence[Any]) -> List[Dict[str, Any]]:
    """``link.updated`` for every link row, and ``fix.claimed`` for a ``claimed_fixed`` one
    that no confirmed verification of its trace precedes (spec Decision 3: claimed means a
    claim nothing has proven). ``row[5]`` is the trace's earliest confirmed verification.

    The claim is judged as of the link's own update time, not as of now. A verification
    stored later is later than that time, so it never takes back a ``fix.claimed`` already
    given out, and an event never vanishes or moves under a cursor; the proof shows up as
    its own ``fix.verified`` after it. Changing the link again re-judges it at its new time,
    as every link update already replaces the link's events."""
    at = as_utc(row[3])
    if at is None:
        return []
    extra = {"link_id": str(row[0]), "status": str(row[2])}
    out = [_event(LINK_UPDATED, str(row[0]), at, row[1], row[4], **extra)]
    if row[2] == CLAIMED_STATUS:
        proven_at = as_utc(row[5]) if len(row) > 5 else None
        if proven_at is None or proven_at > at:
            out.append(_event(FIX_CLAIMED, str(row[0]), at, row[1], row[4], **extra))
    return out


_CONFIRMED = tuple(sorted(CONFIRMED_VERDICTS))
_VERDICTS = _CONFIRMED + tuple(PROOF_FAILED_ORDER)
_MARKS = ", ".join("?" for _ in _VERDICTS)
_CONFIRMED_MARKS = ", ".join("?" for _ in _CONFIRMED)

# (select ... FROM ... [WHERE extra AND], time column, id column, params, mapper). The params
# fill the select's own ``?`` and then the WHERE's, in the order they appear in the text.
# Each select yields (row id, trace id, ...) with the time at index 3 where the mapper reads it.
_SOURCES: Tuple[Tuple[str, str, str, str, Tuple[Any, ...], Callable[..., Any]], ...] = (
    ("SELECT t.id, t.id, t.app_id, t.created_at FROM stepstitch_traces t",
     "", "t.created_at", "t.id", (), _from_trace),
    ("SELECT f.trace_id, f.trace_id, t.app_id, f.frozen_at FROM stepstitch_frozen_repros f "
     "JOIN stepstitch_traces t ON t.id = f.trace_id",
     "f.red_verdict = ?", "f.frozen_at", "f.trace_id", (REPRODUCED,), _from_frozen),
    ("SELECT v.id, v.trace_id, v.verdict, v.created_at, t.app_id "
     "FROM stepstitch_verifications v JOIN stepstitch_traces t ON t.id = v.trace_id",
     f"v.verdict IN ({_MARKS})", "v.created_at", "v.id", _VERDICTS, _from_verification),
    # The last column is the trace's earliest confirmed verification. The mapper compares it
    # with the link's time as parsed times, never as text (SQLite stores times as text).
    ("SELECT l.id, l.trace_id, l.status, l.updated_at, t.app_id, "
     "(SELECT MIN(v.created_at) FROM stepstitch_verifications v "
     f"WHERE v.trace_id = l.trace_id AND v.verdict IN ({_CONFIRMED_MARKS})) "
     "FROM stepstitch_trace_links l JOIN stepstitch_traces t ON t.id = l.trace_id",
     "", "l.updated_at", "l.id", _CONFIRMED, _from_link),
)


def _order(event: Dict[str, Any]) -> Order:
    at = as_utc(event["at"])
    assert at is not None     # events are only built from a parsed time
    return at, event["id"]


def _is_older_schema(exc: BaseException) -> bool:
    from .router import is_older_schema
    return is_older_schema(exc)


async def _read_source(fetchall: FetchAll, source: Tuple[Any, ...], after: Optional[Order],
                       limit: int) -> List[Dict[str, Any]]:
    """Up to ``limit`` events of one source that sort after ``after``, oldest first.

    The database bound is one second early on purpose: stored timestamps differ in text
    form (with or without fractions or an offset), so a text comparison can be off by less
    than a second. The exact test is the Python one on ``(at, id)``, and rows the bound let
    through but the test refuses are skipped, not counted against the limit.
    """
    select, where, time_col, id_col, extra, mapper = source
    clauses = [where] if where else []
    params: List[Any] = list(extra)
    if after is not None:
        clauses.append(f"{time_col} >= ?")
        params.append(after[0] - timedelta(seconds=1))
    sql = select + (" WHERE " + " AND ".join(clauses) if clauses else "")
    sql += f" ORDER BY {time_col} ASC, {id_col} ASC LIMIT ? OFFSET ?"
    kept: List[Dict[str, Any]] = []
    offset = 0
    # Once ``limit`` events are kept, keep reading only while rows share the last kept
    # event's time: a source is never cut inside a same-time run, so what it leaves out is
    # strictly later than everything it supplies, whatever order the database breaks ties in.
    # (Otherwise a deferred row could sort before an event already returned and be skipped
    # by every later page.)
    # A call's read is therefore bounded by the largest run of rows sharing one instant, not
    # by ``limit``. That is acceptable because timestamps are written with microseconds, so
    # a run is a handful of rows, not thousands.
    run_end: Optional[Order] = None
    done = False
    while not done:
        try:
            rows = list(await fetchall(sql, tuple(params) + (limit, offset)) or [])
        except Exception as exc:
            if not _is_older_schema(exc):
                raise
            return kept     # a store that predates this table or column has none of it
        for row in rows:
            for event in mapper(row):
                order = _order(event)
                if after is not None and order <= after:
                    continue
                if len(kept) >= limit:
                    if run_end is None:
                        run_end = max(_order(e) for e in kept)
                    if order[0] != run_end[0]:
                        done = True
                        break
                kept.append(event)
            if done:
                break
        if len(rows) < limit:
            break
        offset += limit
    return kept


async def read_events(fetchall: FetchAll, *, after: Optional[str],
                      limit: int = DEFAULT_LIMIT) -> Dict[str, Any]:
    """One page of the feed after the cursor ``after`` (or from the start when None)."""
    limit = max(1, min(int(limit), MAX_LIMIT))
    cursor = decode_cursor(after) if after else None
    merged: List[Dict[str, Any]] = []
    for source in _SOURCES:
        merged.extend(await _read_source(fetchall, source, cursor, limit))
    merged.sort(key=_order)
    page = merged[:limit]
    nxt = None
    if page:
        at, event_id = _order(page[-1])
        nxt = encode_cursor(at, event_id)
    return {"events": page, "next": nxt}


__all__ = ["EVENT_TYPES", "DEFAULT_LIMIT", "MAX_LIMIT", "CursorError", "read_events",
           "encode_cursor", "decode_cursor"]
