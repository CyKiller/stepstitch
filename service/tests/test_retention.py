"""Unit tests for the split-retention body-purge path.

Uses ``asyncio.run`` rather than pytest-asyncio so the service test extras stay
dependency-light (httpx + pytest only).
"""
import asyncio
from datetime import datetime, timedelta, timezone

from stepstitch_service import purge_expired_traces


class FakeDB:
    def __init__(self, expired_count: int):
        self._expired = expired_count
        self.execute_calls = []
        self.deleted = False

    async def fetchone(self, query, params=()):
        assert "COUNT(*)" in query
        assert "retention_expires_at" in query
        return (self._expired,)

    async def execute(self, query, params=()):
        self.execute_calls.append((query, params))
        assert query.strip().upper().startswith("DELETE")
        if "stepstitch_trace_links" in query:
            return      # the links whose trace is gone; checked in its own tests below
        assert "retention_expires_at" in query.lower()
        self.deleted = True


def test_purge_returns_precount_and_deletes():
    db = FakeDB(expired_count=3)
    deleted = asyncio.run(
        purge_expired_traces(execute=db.execute, fetchone=db.fetchone)
    )
    assert deleted == 3
    assert db.deleted is True


def test_purge_without_fetchone_returns_unknown_count():
    db = FakeDB(expired_count=0)
    deleted = asyncio.run(purge_expired_traces(execute=db.execute))
    assert deleted == -1  # count unknown, but the DELETE still ran
    assert db.deleted is True


def test_purge_uses_supplied_cutoff():
    captured = {}

    async def execute(query, params=()):
        if params:
            captured["cutoff"] = params[0]

    fixed = datetime(2026, 1, 1, tzinfo=timezone.utc)
    asyncio.run(purge_expired_traces(execute=execute, now=fixed))
    assert captured["cutoff"] == fixed


def test_purge_defaults_to_now_utc():
    captured = {}

    async def execute(query, params=()):
        if params:
            captured["cutoff"] = params[0]

    before = datetime.now(timezone.utc) - timedelta(seconds=5)
    asyncio.run(purge_expired_traces(execute=execute))
    after = datetime.now(timezone.utc) + timedelta(seconds=5)
    assert before <= captured["cutoff"] <= after


def test_purge_takes_diagnostics_with_the_traces_they_belong_to():
    """No foreign key does this. A diagnostics row that outlives its trace is unreachable
    by every read path yet still holds the richest data in the store — not deleted, only
    lost. Diagnostics go FIRST, while the expiring trace rows still exist to resolve the
    join; deleting traces first would strand exactly the rows this exists to remove."""
    order = []

    async def execute(query, params=()):
        if "stepstitch_diagnostics" in query:
            order.append("diagnostics")
            assert "SELECT id FROM stepstitch_traces" in query, \
                "diagnostics are found through their expiring traces"
        elif "stepstitch_trace_links" in query:
            order.append("links")
        else:
            order.append("traces")

    asyncio.run(purge_expired_traces(execute=execute))
    assert order == ["diagnostics", "traces", "links"]


def test_purge_survives_a_store_without_a_diagnostics_table():
    """A pre-0008 store has no diagnostics table; the body purge must still run."""
    ran = []

    async def execute(query, params=()):
        if "stepstitch_diagnostics" in query:
            raise RuntimeError("no such table: stepstitch_diagnostics")
        if "stepstitch_trace_links" in query:
            raise RuntimeError("no such table: stepstitch_trace_links")
        ran.append("traces")

    asyncio.run(purge_expired_traces(execute=execute))
    assert ran == ["traces"]


# --- links go with the traces they belong to, on a real store --------------------------

def _store(tmp_path):
    from stepstitch_service.host.localdb import build_local_db_callables, connect_local
    conn = connect_local(tmp_path / "purge.db")
    return conn, build_local_db_callables(conn)


def _seed(conn, now):
    for tid, expires in (("old", now - timedelta(days=1)), ("kept", now + timedelta(days=9))):
        conn.execute(
            "INSERT INTO stepstitch_traces (id, app_id, user_id, footsteps, trace_metadata, "
            "retention_expires_at, created_at) VALUES (?, 'a', 'u', '[]', '{}', ?, ?)",
            (tid, expires.isoformat(), now.isoformat()))
    for lid, tid in (("l-old-1", "old"), ("l-old-2", "old"), ("l-kept", "kept")):
        conn.execute(
            "INSERT INTO stepstitch_trace_links (id, trace_id, kind, label, url, status, "
            "created_by, created_at, updated_at) VALUES (?, ?, 'ticket', 'Ticket for a "
            "customer', 'https://t.example.test/1', 'open', 'admin', ?, ?)",
            (lid, tid, now.isoformat(), now.isoformat()))


def test_a_purge_deletes_the_links_of_the_traces_it_deletes_and_no_others(tmp_path):
    now = datetime(2026, 12, 3, tzinfo=timezone.utc)
    conn, (execute, fetchone, _) = _store(tmp_path)
    try:
        _seed(conn, now)
        assert asyncio.run(purge_expired_traces(
            execute=execute, fetchone=fetchone, now=now)) == 1
        left = conn.execute("SELECT id FROM stepstitch_trace_links ORDER BY id").fetchall()
        assert left == [("l-kept",)]
    finally:
        conn.close()


def test_a_purge_also_removes_a_link_left_behind_by_an_earlier_trace_delete(tmp_path):
    now = datetime(2026, 12, 3, tzinfo=timezone.utc)
    conn, (execute, fetchone, _) = _store(tmp_path)
    try:
        _seed(conn, now)
        conn.execute("DELETE FROM stepstitch_traces WHERE id = 'kept'")   # no purge ran
        asyncio.run(purge_expired_traces(execute=execute, fetchone=fetchone, now=now))
        assert conn.execute("SELECT count(*) FROM stepstitch_trace_links").fetchone() == (0,)
    finally:
        conn.close()


def test_a_real_failure_deleting_links_is_not_swallowed():
    async def execute(query, params=()):
        if "stepstitch_trace_links" in query:
            raise RuntimeError("connection lost")

    try:
        asyncio.run(purge_expired_traces(execute=execute))
    except RuntimeError as exc:
        assert "connection lost" in str(exc)
    else:
        raise AssertionError("a real error must surface")
