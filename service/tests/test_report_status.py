"""The status a reporter can be shown: the pure derivation and the route's either-credential
auth, over an in-memory store. The real host (agent tokens, SQLite) is in
``server/tests/test_report_status_host.py``."""
from datetime import datetime, timezone

from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient

from stepstitch_service import create_stepstitch_router, generate_playwright_test
from stepstitch_service.report_status import newest, report_status

_URL = "/api/stepstitch/v1/session/{}/status"
T0 = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)


# --- the derivation -----------------------------------------------------------------------

def test_nothing_recorded_is_received():
    assert report_status(frozen=None, verifications=[], links=[]) == "received"


def test_a_measured_red_run_is_in_progress():
    assert report_status(frozen={"red_verdict": "reproduced"}, verifications=[],
                         links=[]) == "in_progress"


def test_a_link_is_in_progress():
    assert report_status(frozen=None, verifications=[], links=[{"kind": "ticket"}]) \
        == "in_progress"


def test_any_verification_is_in_progress_until_proven():
    assert report_status(frozen=None, verifications=[{"verdict": "still_failing"}],
                         links=[]) == "in_progress"


def test_a_proven_fix_is_fixed_whatever_else_is_on_file():
    assert report_status(
        frozen={"red_verdict": "reproduced"},
        verifications=[{"verdict": "still_failing"}, {"verdict": "confirmed_fixed"}],
        links=[{"kind": "pull_request"}]) == "fixed"


def test_null_referee_columns_do_not_make_progress_on_their_own():
    assert report_status(frozen={"red_verdict": None, "red_runs": None, "red_failures": None},
                         verifications=[], links=[]) == "received"


def test_newest_compares_mixed_stored_forms():
    assert newest([None, "2026-12-03 09:00:00", datetime(2026, 12, 3, 10, 0),
                   "2026-12-03T08:00:00+00:00", "garbage"]) == "2026-12-03T10:00:00+00:00"
    assert newest([None, "garbage"]) is None


# --- the route ----------------------------------------------------------------------------

class StatusDB:
    def __init__(self):
        self.traces = {"t1": ("alice", T0, None)}   # (user_id, created_at, fingerprint)
        self.frozen = {}          # trace -> (red_verdict, frozen_at)
        self.verifications = {}   # trace -> [(verdict, created_at)]
        self.links = {}           # trace -> [(updated_at,)]
        self.missing = set()      # tables that "do not exist"

    def _need(self, table):
        if table in self.missing:
            raise RuntimeError(f"no such table: {table}")

    async def execute(self, query, params=()):
        pass

    async def fetchone(self, query, params=()):
        q = " ".join(query.split())
        if q.startswith("SELECT user_id, created_at, fingerprint FROM stepstitch_traces"):
            return self.traces.get(params[0])
        if q.startswith("SELECT red_verdict, frozen_at FROM stepstitch_frozen_repros"):
            self._need("stepstitch_frozen_repros")
            return self.frozen.get(params[0])
        raise AssertionError(f"unexpected read: {q}")

    async def fetchall(self, query, params=()):
        q = " ".join(query.split())
        if q.startswith("SELECT verdict, created_at FROM stepstitch_verifications"):
            self._need("stepstitch_verifications")
            return self.verifications.get(params[0], [])
        if q.startswith("SELECT updated_at FROM stepstitch_trace_links"):
            self._need("stepstitch_trace_links")
            return self.links.get(params[0], [])
        raise AssertionError(f"unexpected read: {q}")


def _app(db, user_dep=None):
    """Two real credentials: 'admin-tok' is an operator, 'alice-tok' / 'bob-tok' are
    reporters. Each dependency refuses the other's credential, as the shipped host does."""
    def require_admin(authorization: str = Header(default=None)):
        if authorization != "Bearer admin-tok":
            raise HTTPException(status_code=401, detail="admin required")
        return {"user_id": "admin"}

    def get_user_id(authorization: str = Header(default=None)):
        who = {"Bearer alice-tok": "alice", "Bearer bob-tok": "bob"}.get(authorization)
        if who is None:
            raise HTTPException(status_code=401, detail="ingest required")
        return who

    router = create_stepstitch_router(
        get_user_id=user_dep or get_user_id, require_admin=require_admin,
        execute=db.execute, fetchone=db.fetchone, fetchall=db.fetchall,
        generate_playwright_test=generate_playwright_test)
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app)


def _get(client, token, trace="t1"):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.get(_URL.format(trace), headers=headers)


def test_a_new_report_is_received_and_carries_only_three_keys():
    r = _get(_app(StatusDB()), "alice-tok")
    assert r.status_code == 200
    assert r.json() == {"trace_id": "t1", "status": "received",
                        "updated_at": T0.isoformat()}


def test_response_carries_no_report_text():
    db = StatusDB()
    db.frozen["t1"] = ("reproduced", T0)
    db.links["t1"] = [(T0,)]
    assert set(_get(_app(db), "alice-tok").json()) == {"trace_id", "status", "updated_at"}


def test_a_measured_red_run_reads_in_progress():
    db = StatusDB()
    db.frozen["t1"] = ("reproduced", datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc))
    r = _get(_app(db), "alice-tok").json()
    assert r["status"] == "in_progress"
    assert r["updated_at"] == "2026-12-03T10:00:00+00:00"


def test_a_proven_fix_reads_fixed_and_updated_at_is_the_newest_event():
    db = StatusDB()
    db.frozen["t1"] = ("reproduced", datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc))
    db.verifications["t1"] = [
        ("confirmed_fixed", datetime(2026, 12, 3, 11, 0, tzinfo=timezone.utc))]
    db.links["t1"] = [("2026-12-03 12:30:00",)]
    r = _get(_app(db), "alice-tok").json()
    assert r["status"] == "fixed"
    assert r["updated_at"] == "2026-12-03T12:30:00+00:00"


def test_null_referee_columns_do_not_make_progress_on_their_own_route():
    db = StatusDB()
    db.frozen["t1"] = (None, T0)
    assert _get(_app(db), "alice-tok").json()["status"] == "received"


def test_the_submitting_identity_can_read_its_own_status():
    assert _get(_app(StatusDB()), "alice-tok").status_code == 200


def test_another_identity_gets_404_not_403():
    client = _app(StatusDB())
    other = _get(client, "bob-tok")
    missing = _get(client, "bob-tok", trace="nope")
    assert other.status_code == 404
    assert other.status_code == missing.status_code
    assert other.json() == missing.json()
    # and the operator sees the real answer about a missing trace the same way
    assert _get(client, "admin-tok", trace="nope").json() == missing.json()


def test_an_operator_can_read_any_trace():
    assert _get(_app(StatusDB()), "admin-tok").json()["status"] == "received"


def test_no_credential_is_401_and_a_wrong_one_is_too():
    client = _app(StatusDB())
    assert _get(client, None).status_code == 401
    assert _get(client, "ssa_agent-token").status_code == 401


def test_a_store_without_the_newer_tables_reads_received():
    db = StatusDB()
    db.missing = {"stepstitch_frozen_repros", "stepstitch_verifications",
                  "stepstitch_trace_links"}
    r = _get(_app(db), "alice-tok")
    assert r.json()["status"] == "received"


def test_a_real_failure_is_not_read_as_nothing_recorded():
    db = StatusDB()

    async def boom(query, params=()):
        raise RuntimeError("connection lost")

    db.fetchall = boom
    client = _app(db)
    client = TestClient(client.app, raise_server_exceptions=False)
    assert client.get(_URL.format("t1"),
                      headers={"Authorization": "Bearer alice-tok"}).status_code == 500


def test_the_route_is_get_only():
    r = _app(StatusDB()).post("/api/stepstitch/v1/session/t1/status",
                              headers={"Authorization": "Bearer admin-tok"})
    assert r.status_code == 405


def test_an_identity_of_none_cannot_read_a_trace_stored_without_an_owner():
    db = StatusDB()
    db.traces["t1"] = (None, T0, None)
    client = _app(db, user_dep=lambda: None)
    assert client.get(_URL.format("t1")).status_code == 404
    # the string "None" is not a stand-in for a missing owner either
    db.traces["t1"] = ("None", T0, None)
    assert client.get(_URL.format("t1")).status_code == 404


def test_a_failing_identity_provider_surfaces_instead_of_reading_as_a_refusal():
    def down():
        raise HTTPException(status_code=503, detail="identity provider unavailable")

    r = _app(StatusDB(), user_dep=down).get(_URL.format("t1"))
    assert r.status_code == 503
    # both dependencies are evaluated, so the outage is not hidden from an operator either
    assert _get(_app(StatusDB(), user_dep=down), "admin-tok").status_code == 503


# --- "fixed" is judged per failure, as on the board (spec Decision 3) ---------------------

_FP = ('{"route": "/transfer", "diagnostic_type": "api_error", "failing_status": 500, '
       '"exception_type": null, "diagnostic_endpoint": null, "terminal_selector": null}')
_OTHER_FP = _FP.replace("/transfer", "/login")


def _sqlite_app(tmp_path):
    from stepstitch_service.host.localdb import build_local_db_callables, connect_local
    conn = connect_local(tmp_path / "status.db")
    execute, fetchone, fetchall = build_local_db_callables(conn)
    router = create_stepstitch_router(
        get_user_id=lambda: "nobody", require_admin=lambda: {"user_id": "admin"},
        execute=execute, fetchone=fetchone, fetchall=fetchall,
        generate_playwright_test=generate_playwright_test)
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app), conn


def _report(conn, tid, at, fp, app="web"):
    conn.execute(
        "INSERT INTO stepstitch_traces (id, app_id, user_id, footsteps, trace_metadata, "
        "created_at, fingerprint) VALUES (?, ?, 'u', '[]', '{}', ?, ?)", (tid, app, at, fp))


def test_a_report_of_a_failure_proven_on_another_report_reads_fixed(tmp_path):
    client, conn = _sqlite_app(tmp_path)
    try:
        # The review's probe: two reports of one bug, in two apps; proven on the older,
        # a claimed link on the newer (the one the board shows as the failure's report).
        _report(conn, "a", "2026-12-03T09:00:00+00:00", _FP, app="web")
        _report(conn, "b", "2026-12-03T10:00:00+00:00", _FP, app="ios")
        _report(conn, "c", "2026-12-03T10:00:00+00:00", _OTHER_FP)
        conn.execute(
            "INSERT INTO stepstitch_verifications (id, trace_id, pre_passed, post_passed, "
            "verdict, evidence_grade, created_at) VALUES ('v1', 'a', 0, 1, "
            "'confirmed_fixed', 'asserted', '2026-12-03T11:00:00+00:00')")
        conn.execute(
            "INSERT INTO stepstitch_trace_links (id, trace_id, kind, label, url, status, "
            "created_by, created_at, updated_at) VALUES ('l1', 'b', 'pull_request', 'PR', "
            "'https://git.example.test/pull/1', 'claimed_fixed', 'admin', "
            "'2026-12-03T10:30:00+00:00', '2026-12-03T10:30:00+00:00')")
        b = client.get(_URL.format("b")).json()
        assert b == {"trace_id": "b", "status": "fixed",
                     "updated_at": "2026-12-03T11:00:00+00:00"}
        assert client.get(_URL.format("a")).json()["status"] == "fixed"
        assert client.get(_URL.format("c")).json()["status"] == "received"   # another bug
    finally:
        conn.close()


def test_a_proof_kept_after_its_report_was_purged_still_reads_fixed(tmp_path):
    client, conn = _sqlite_app(tmp_path)
    try:
        _report(conn, "a", "2026-12-03T09:00:00+00:00", _FP)
        _report(conn, "b", "2026-12-03T10:00:00+00:00", _FP)
        conn.execute(
            "INSERT INTO stepstitch_verifications (id, trace_id, pre_passed, post_passed, "
            "verdict, evidence_grade, fingerprint, created_at) VALUES ('v1', 'a', 0, 1, "
            "'confirmed_fixed', 'asserted', ?, '2026-12-03T11:00:00+00:00')", (_FP,))
        conn.execute("DELETE FROM stepstitch_traces WHERE id = 'a'")      # retention
        assert client.get(_URL.format("b")).json()["status"] == "fixed"
    finally:
        conn.close()
