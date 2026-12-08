"""Split-retention cleanup for StepStitch trace bodies.

Reg S-P reconciliation (the "two clocks" rule from contracts/stepstitch.md):

* Trace **bodies** (``footsteps`` / ``explanation``) are minimized — purged once their
  ``retention_expires_at`` window elapses. This shrinks the standing NPI surface.
* Access / audit **records** live in the host's audit store on a *separate* 5-year
  clock. Purging a body therefore never destroys the record of who touched it.

This module owns only the body-purge half. The host wires it into its existing
job-cleanup precedent (a periodic background loop and/or an admin-triggered endpoint).
It is intentionally driver-agnostic: ``execute`` / ``fetchone`` use ``?`` placeholders
and the host adapts them to its DB driver.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Optional

logger = logging.getLogger("stepstitch")

ExecuteFn = Callable[..., Awaitable[Any]]
FetchOneFn = Callable[..., Awaitable[Optional[Any]]]

_COUNT_SQL = (
    "SELECT COUNT(*) FROM stepstitch_traces "
    "WHERE retention_expires_at IS NOT NULL AND retention_expires_at < ?"
)
# Diagnostics first, while the expiring trace rows still exist to resolve the join —
# there is no foreign key doing this for us, and a diagnostics row that outlives its
# trace is unreachable by every read path yet still holds the richest data in the store.
_DELETE_DIAGNOSTICS_SQL = (
    "DELETE FROM stepstitch_diagnostics WHERE trace_id IN ("
    "SELECT id FROM stepstitch_traces "
    "WHERE retention_expires_at IS NOT NULL AND retention_expires_at < ?)"
)
_DELETE_SQL = (
    "DELETE FROM stepstitch_traces "
    "WHERE retention_expires_at IS NOT NULL AND retention_expires_at < ?"
)
# Links go AFTER the traces, as every link whose trace no longer exists. A link row carries
# an operator-written label (often a ticket title that can name a customer) and a URL, and
# with its trace gone no read path reaches it: not deleted, only lost. Sweeping by "trace
# gone" rather than by the purge's own predicate also takes a link written for a trace
# while that trace was being deleted, and finishes the job if an earlier sweep failed.
DELETE_ORPHANED_LINKS_SQL = (
    "DELETE FROM stepstitch_trace_links WHERE NOT EXISTS ("
    "SELECT 1 FROM stepstitch_traces t WHERE t.id = stepstitch_trace_links.trace_id)"
)


async def delete_orphaned_links(execute: ExecuteFn) -> None:
    """Delete every link whose trace no longer exists. Run after any trace delete (the
    retention purge and erase-by-user). A store that predates the links table has none."""
    try:
        await execute(DELETE_ORPHANED_LINKS_SQL, ())
    except Exception as exc:
        from .router import is_older_schema
        if not is_older_schema(exc):
            raise
        logger.debug("stepstitch: no links table to purge", exc_info=True)


async def purge_expired_traces(
    *,
    execute: ExecuteFn,
    fetchone: Optional[FetchOneFn] = None,
    now: Optional[datetime] = None,
) -> int:
    """Delete trace bodies whose retention window has elapsed, with their diagnostics
    and their links.

    Returns the number of rows purged when ``fetchone`` is supplied (a pre-count, since
    many async drivers — e.g. asyncpg — do not surface a rowcount on ``execute``);
    otherwise returns ``-1`` to mean "purged, count unknown". Never raises on an empty
    table.
    """
    cutoff = now or datetime.now(timezone.utc)

    count = -1
    if fetchone is not None:
        row = await fetchone(_COUNT_SQL, (cutoff,))
        if row is not None:
            try:
                count = int(row[0])
            except (TypeError, ValueError, IndexError):
                count = -1

    try:
        await execute(_DELETE_DIAGNOSTICS_SQL, (cutoff,))
    except Exception:
        # A pre-0008 store has no diagnostics table. The body purge must not fail with it.
        logger.debug("stepstitch: no diagnostics table to purge", exc_info=True)
    await execute(_DELETE_SQL, (cutoff,))
    await delete_orphaned_links(execute)
    logger.info(
        "stepstitch retention purge cutoff=%s deleted=%s", cutoff.isoformat(), count
    )
    return count
