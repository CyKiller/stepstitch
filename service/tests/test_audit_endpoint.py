"""The operator audit read endpoint (``GET /audit``).

Governance proof: every operator read is recorded to ``stepstitch_audit`` and an operator
can read that trail back — admin-gated, and reading it is itself audited. This is NOT an
MCP/Copilot tool (agents never see the audit log); ``test_mcp_surface.py`` guards that the
agent surface stays the eight read/draft tools only.
"""
import json
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from stepstitch_service import create_stepstitch_router, generate_playwright_test

_PFX = "/api/stepstitch/v1"


class AuditDB:
    """Persists audit rows (mirroring the host's make_db_audit) and answers the audit SELECT."""

    def __init__(self):
        self.audit_rows = []  # (id, action, actor, detail_json, created_at)

    async def execute(self, query, params=()):
        q = " ".join(query.split()).upper()
        if q.startswith("INSERT INTO STEPSTITCH_AUDIT"):
            self.audit_rows.append(tuple(params))

    async def fetchone(self, query, params=()):
        return None

    async def fetchall(self, query, params=()):
        q = " ".join(query.split())
        if "FROM stepstitch_audit" in q:
            rows = sorted(self.audit_rows, key=lambda r: r[4], reverse=True)
            if "WHERE action = ?" in q:
                rows = [r for r in rows if r[1] == params[0]]
            return rows[: params[-1]]  # honor LIMIT (last param)
        return []


def _client(require_admin=None):
    db = AuditDB()

    async def audit(action, actor, detail):
        await db.execute(
            "INSERT INTO stepstitch_audit (id, action, actor, detail, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), action, actor, json.dumps(detail),
             datetime.now(timezone.utc)),
        )

    router = create_stepstitch_router(
        get_user_id=lambda: "user-1",
        require_admin=require_admin or (lambda: {"user_id": "admin-1"}),
        execute=db.execute, fetchone=db.fetchone, fetchall=db.fetchall,
        audit=audit, generate_playwright_test=generate_playwright_test,
    )
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app), db


def test_audit_read_returns_recorded_actions_and_is_itself_audited():
    client, db = _client()

    # A normal operator read records an audit row.
    assert client.get(f"{_PFX}/sessions?limit=5").status_code == 200

    out = client.get(f"{_PFX}/audit").json()
    actions = [e["action"] for e in out["entries"]]
    assert "stepstitch.list" in actions

    # detail round-trips as structured JSON (never a raw string blob).
    listed = next(e for e in out["entries"] if e["action"] == "stepstitch.list")
    assert isinstance(listed["detail"], dict)

    # Reading the audit log is itself audited.
    out2 = client.get(f"{_PFX}/audit").json()
    assert "stepstitch.audit_read" in [e["action"] for e in out2["entries"]]


def test_audit_action_filter():
    client, _ = _client()
    client.get(f"{_PFX}/sessions")
    client.get(f"{_PFX}/audit")  # records stepstitch.audit_read
    filtered = client.get(f"{_PFX}/audit?action=stepstitch.list").json()["entries"]
    assert filtered and all(e["action"] == "stepstitch.list" for e in filtered)


def test_audit_is_admin_gated():
    def deny():
        raise HTTPException(status_code=401, detail="admin required")

    client, _ = _client(require_admin=deny)
    assert client.get(f"{_PFX}/audit").status_code == 401


# --- paging -------------------------------------------------------------------------------
# Real store (SQLite), because paging is a property of the query, not of a fake.

def _paged_client(tmp_path, rows):
    from stepstitch_service.host.localdb import build_local_db_callables, connect_local

    conn = connect_local(tmp_path / "audit.db")
    execute, fetchone, fetchall = build_local_db_callables(conn)

    async def seed():
        for rid, action, when in rows:
            await execute(
                "INSERT INTO stepstitch_audit (id, action, actor, detail, created_at) "
                "VALUES (?, ?, ?, ?, ?)", (rid, action, "a", "{}", when))

    import asyncio
    asyncio.run(seed())

    async def audit(action, actor, detail):
        return None  # the read's own audit row must not join the pages under test

    router = create_stepstitch_router(
        get_user_id=lambda: "user-1", require_admin=lambda: {"user_id": "admin-1"},
        execute=execute, fetchone=fetchone, fetchall=fetchall,
        audit=audit, generate_playwright_test=generate_playwright_test)
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app), conn


def test_audit_pages_back_to_the_first_row_without_repeats(tmp_path):
    base = datetime(2026, 12, 1, tzinfo=timezone.utc)
    # Runs of rows sharing one timestamp, straddling every page boundary of size 4.
    rows = [(f"id{n:03d}", "x", base + timedelta(seconds=n // 5)) for n in range(23)]
    client, conn = _paged_client(tmp_path, rows)
    try:
        seen, cursor, pages = [], None, 0
        while True:
            q = f"{_PFX}/audit?limit=4" + (f"&before={cursor}" if cursor else "")
            out = client.get(q).json()
            seen += [e["id"] for e in out["entries"]]
            pages += 1
            cursor = out["next"]
            if cursor is None:
                break
            assert pages < 20
        assert len(seen) == 23 and len(set(seen)) == 23
        assert seen == sorted((r[0] for r in rows), key=lambda i: (
            rows[int(i[2:])][2], i), reverse=True)
    finally:
        conn.close()


def test_audit_without_before_is_unchanged(tmp_path):
    base = datetime(2026, 12, 1, tzinfo=timezone.utc)
    rows = [(f"id{n}", "x", base + timedelta(seconds=n)) for n in range(3)]
    client, conn = _paged_client(tmp_path, rows)
    try:
        out = client.get(f"{_PFX}/audit").json()
        assert [e["id"] for e in out["entries"]] == ["id2", "id1", "id0"]
        assert set(out) == {"status", "entries", "next"} and out["next"] is None
        assert set(out["entries"][0]) == {"id", "action", "actor", "detail", "created_at"}
        # Exactly a full page is the end too: nothing follows it.
        assert client.get(f"{_PFX}/audit?limit=3").json()["next"] is None
        assert client.get(f"{_PFX}/audit?limit=2").json()["next"] is not None
    finally:
        conn.close()


def test_a_malformed_cursor_is_a_plain_400(tmp_path):
    client, conn = _paged_client(tmp_path, [])
    try:
        for bad in ("nope", "e30", "WyJ4Il0"):
            assert client.get(f"{_PFX}/audit?before={bad}").status_code == 400, bad
    finally:
        conn.close()


def test_an_overlong_cursor_is_refused_before_it_is_read(tmp_path):
    client, conn = _paged_client(tmp_path, [])
    try:
        assert client.get(f"{_PFX}/audit?before={'A' * 513}").status_code == 422
    finally:
        conn.close()
