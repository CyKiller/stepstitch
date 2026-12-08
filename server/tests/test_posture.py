"""The facts the Security page shows, and the agent token's "last used" time.

Every key in the posture is one the host can back; a fact it cannot back is absent, never
null-filled. The one thing that stays when it is zero is a real count.
"""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from importlib import metadata

from fastapi.testclient import TestClient
from stepstitch_service.host.posture import SOURCE_PYPROJECT, posture, service_version

from server.audit import make_db_audit
from server.auth import build_auth
from server.demo_app import build_demo_app
from server.host import build_app
from server.localdb import build_local_db_callables, connect_local

ADMIN = "admin-secret"
INGEST = "ingest-secret"
NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def _bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


def _stack(tmp_path, durable_audit=True, **kwargs):
    conn = connect_local(tmp_path / "local.db")
    execute, fetchone, fetchall = build_local_db_callables(conn)
    get_user_id, require_admin = build_auth(ADMIN, INGEST)
    if durable_audit:
        kwargs["audit"] = make_db_audit(execute)
    app = build_app(
        get_user_id=get_user_id, require_admin=require_admin,
        execute=execute, fetchone=fetchone, fetchall=fetchall,
        admin_token=ADMIN, ingest_token=INGEST, **kwargs)
    return TestClient(app), conn, (execute, fetchone, fetchall)


def _add_trace(execute, tid, user, when, sdk=None):
    meta = {"sdk_version": sdk} if sdk else {}
    asyncio.run(execute(
        "INSERT INTO stepstitch_traces (id, app_id, user_id, footsteps, trace_metadata, "
        "created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (tid, "app", user, "[]", json.dumps(meta), when)))


def _add_audit(execute, aid, action, when, detail=None, actor="a"):
    asyncio.run(execute(
        "INSERT INTO stepstitch_audit (id, action, actor, detail, created_at) "
        "VALUES (?, ?, ?, ?, ?)", (aid, action, actor, json.dumps(detail or {}), when)))


def _posture(fetchone, fetchall, **kw):
    return asyncio.run(posture(fetchone=fetchone, fetchall=fetchall, profile="p",
                               retention_days=30, now=NOW, **kw))


def test_posture_omits_what_the_host_does_not_know(tmp_path):
    _, conn, (_, fetchone, fetchall) = _stack(tmp_path)
    try:
        out = _posture(fetchone, fetchall)
        assert "last_report_at" not in out
        assert "sdk_version" not in out
        assert "purge_interval_hours" not in out
        assert out["profile"] == "p" and out["retention_days"] == 30
        # Real zeros stay: the audit table exists and holds no refusals.
        assert out["scrub_refusals_7d"] == 0 and out["distinct_users"] == 0
        assert None not in out.values()
    finally:
        conn.close()


def test_posture_reports_what_it_can_back(tmp_path):
    _, conn, (execute, fetchone, fetchall) = _stack(tmp_path)
    try:
        _add_trace(execute, "t1", "u1", NOW - timedelta(days=2), sdk="0.8.0")
        _add_trace(execute, "t2", "u2", NOW - timedelta(hours=1), sdk="0.9.0")
        out = _posture(fetchone, fetchall, purge_interval_hours=1)
        assert out["last_report_at"] == (NOW - timedelta(hours=1)).isoformat()
        assert out["sdk_version"] == "0.9.0"
        assert out["distinct_users"] == 2
        assert out["purge_interval_hours"] == 1
        assert out["service_version"] == service_version()
    finally:
        conn.close()


def test_scrub_refusals_count_only_the_last_7_days_by_the_clock(tmp_path):
    _, conn, (execute, fetchone, fetchall) = _stack(tmp_path)
    try:
        _add_audit(execute, "r1", "stepstitch.scrub_reject", NOW - timedelta(days=6, hours=23))
        _add_audit(execute, "r2", "stepstitch.scrub_reject", NOW - timedelta(days=1))
        _add_audit(execute, "r3", "stepstitch.scrub_reject", NOW - timedelta(days=8))
        _add_audit(execute, "o1", "stepstitch.list", NOW - timedelta(days=1))
        assert _posture(fetchone, fetchall)["scrub_refusals_7d"] == 2
        later = asyncio.run(posture(fetchone=fetchone, fetchall=fetchall, profile="p",
                                    retention_days=30, now=NOW + timedelta(days=2)))
        assert later["scrub_refusals_7d"] == 1
    finally:
        conn.close()


def test_distinct_users_is_one_on_a_shared_token_host(tmp_path):
    client, conn, (execute, fetchone, fetchall) = _stack(tmp_path)
    try:
        for i in range(3):
            _add_trace(execute, f"t{i}", "ingest-shared", NOW - timedelta(minutes=i))
        assert _posture(fetchone, fetchall)["distinct_users"] == 1
    finally:
        conn.close()


def test_posture_route_is_admin_only_and_carries_the_launch_interval(tmp_path):
    client, conn, _ = _stack(tmp_path, purge_interval_hours=0.5)
    try:
        assert client.get("/admin/posture").status_code in (401, 403)
        assert client.get("/admin/posture", headers=_bearer(INGEST)).status_code in (401, 403)
        out = client.get("/admin/posture", headers=_bearer(ADMIN)).json()
        assert out["purge_interval_hours"] == 0.5
        assert out["profile"] == "financial-services-enterprise"
    finally:
        conn.close()


class Clock:
    def __init__(self, at):
        self.at = at

    def __call__(self):
        return self.at


def _register(client, name, scope):
    r = client.post("/admin/agents", json={"name": name, "scope": scope},
                    headers=_bearer(ADMIN))
    assert r.status_code == 200, r.text
    return r.json()["id"], r.json()["token"]


def _last_used(client):
    return {a["name"]: a["last_used"] for a in client.get(
        "/admin/agents", headers=_bearer(ADMIN)).json()["agents"]}


def test_agents_list_carries_last_used(tmp_path):
    clock = Clock(NOW)
    client, conn, _ = _stack(tmp_path, clock=clock)
    try:
        _, used = _register(client, "used", "repros")
        _, idle = _register(client, "idle", "repros")
        assert client.get("/api/stepstitch/v1/events", headers=_bearer(used)).status_code == 200
        # A refused request is not a use.
        assert client.get("/admin/posture", headers=_bearer(idle)).status_code in (401, 403)
        assert client.get("/api/stepstitch/v1/audit",
                          headers=_bearer(idle)).status_code == 403
        assert _last_used(client) == {"used": NOW.isoformat(), "idle": None}
    finally:
        conn.close()


def test_a_polling_agent_does_not_push_another_tokens_last_use_out(tmp_path):
    # The review's case: a console polls /events with one token every few seconds; the CI
    # token was used an hour earlier and must still say so.
    clock = Clock(NOW - timedelta(hours=1))
    client, conn, _ = _stack(tmp_path, clock=clock)
    try:
        _, poller = _register(client, "console", "repros")
        _, ci = _register(client, "ci", "verify")
        assert client.get("/api/stepstitch/v1/session/nope/playwright",
                          headers=_bearer(ci)).status_code in (200, 404)
        for n in range(250):          # more accesses than any window of recent rows
            clock.at = NOW - timedelta(seconds=5 * (250 - n))
            client.get("/api/stepstitch/v1/events", headers=_bearer(poller))
        used = _last_used(client)
        assert used["ci"] == (NOW - timedelta(hours=1)).isoformat()
        assert used["console"] is not None
    finally:
        conn.close()


def test_last_used_is_written_at_most_once_a_minute_per_agent(tmp_path):
    clock = Clock(NOW)
    client, conn, (execute, fetchone, fetchall) = _stack(tmp_path, clock=clock)
    try:
        _, token = _register(client, "poller", "repros")
        writes = []
        real = conn.execute

        class Counting:
            def __getattr__(self, name):
                return getattr(conn, name)

            def execute(self, sql, *args):
                if sql.startswith("UPDATE stepstitch_agents SET last_used_at"):
                    writes.append(args)
                return real(sql, *args)

        # Count the statements the host sends: rebuild it over a counting connection.
        counted = Counting()
        from server.localdb import build_local_db_callables
        ex, fo, fa = build_local_db_callables(counted)
        get_user_id, require_admin = build_auth(ADMIN, INGEST)
        app = TestClient(build_app(
            get_user_id=get_user_id, require_admin=require_admin, execute=ex,
            fetchone=fo, fetchall=fa, admin_token=ADMIN, ingest_token=INGEST,
            audit=make_db_audit(ex), clock=clock))
        for second in (0, 10, 59):
            clock.at = NOW + timedelta(seconds=second)
            assert app.get("/api/stepstitch/v1/events", headers=_bearer(token)).status_code == 200
        assert len(writes) == 1
        assert _last_used(app)["poller"] == NOW.isoformat()
        clock.at = NOW + timedelta(seconds=61)
        app.get("/api/stepstitch/v1/events", headers=_bearer(token))
        assert len(writes) == 2
        assert _last_used(app)["poller"] == (NOW + timedelta(seconds=61)).isoformat()
        # A second worker on the same store, a few seconds later: its statement writes
        # nothing, because the row was stamped under a minute ago.
        other = TestClient(build_app(
            get_user_id=get_user_id, require_admin=require_admin, execute=ex,
            fetchone=fo, fetchall=fa, admin_token=ADMIN, ingest_token=INGEST, clock=clock))
        clock.at = NOW + timedelta(seconds=70)
        other.get("/api/stepstitch/v1/events", headers=_bearer(token))
        assert _last_used(app)["poller"] == (NOW + timedelta(seconds=61)).isoformat()
    finally:
        conn.close()


def test_a_store_without_the_column_lists_agents_with_a_null_last_used():
    import re
    import sqlite3

    from stepstitch_service.host.db import SCHEMA_SQL

    # A store made before the column (a Postgres host not yet migrated): agent access
    # still works, and every last_used reads null.
    old = re.sub(r",\s*--[^\n]*\n\s*--[^\n]*\n\s*last_used_at TIMESTAMPTZ", "", SCHEMA_SQL)
    assert old != SCHEMA_SQL
    conn = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None)
    try:
        conn.executescript(old)
        assert "last_used_at" not in {r[1] for r in conn.execute(
            "PRAGMA table_info(stepstitch_agents)")}
        execute, fetchone, fetchall = build_local_db_callables(conn)
        get_user_id, require_admin = build_auth(ADMIN, INGEST)
        client = TestClient(build_app(
            get_user_id=get_user_id, require_admin=require_admin, execute=execute,
            fetchone=fetchone, fetchall=fetchall, admin_token=ADMIN, ingest_token=INGEST))
        _, token = _register(client, "old-store", "repros")
        assert client.get("/api/stepstitch/v1/events", headers=_bearer(token)).status_code == 200
        assert _last_used(client) == {"old-store": None}
    finally:
        conn.close()


def test_the_service_version_is_the_running_codes_own(tmp_path):
    # From a source checkout the package's pyproject.toml is the truth; the installed
    # distribution's metadata can name an older release.
    text = SOURCE_PYPROJECT.read_text(encoding="utf-8")
    version = text.split('version = "', 1)[1].split('"', 1)[0]
    assert service_version() == version
    other = tmp_path / "pyproject.toml"
    other.write_text('[project]\nname = "something-else"\nversion = "9.9.9"\n')
    try:
        expected = metadata.version("stepstitch-service")
    except metadata.PackageNotFoundError:
        expected = None
    assert service_version(other) == expected
    assert service_version(tmp_path / "missing.toml") == expected


def test_the_hosted_sample_answers_a_minimal_posture():
    client = TestClient(build_demo_app())
    out = client.get("/admin/posture").json()
    assert out["retention_days"] == 30 and "profile" in out
    assert None not in out.values()


def test_a_host_without_a_durable_audit_sink_does_not_count_refusals(tmp_path):
    # The default sink only logs, so the table never receives scrub refusals: a 0 would be
    # a number the host cannot back.
    client, conn, _ = _stack(tmp_path, durable_audit=False)
    try:
        out = client.get("/admin/posture", headers=_bearer(ADMIN)).json()
        assert "scrub_refusals_7d" not in out and out["distinct_users"] == 0
    finally:
        conn.close()


def test_a_registered_agent_token_cannot_read_the_posture(tmp_path):
    client, conn, _ = _stack(tmp_path)
    try:
        for scope in ("repros", "verify", "admin"):
            made = client.post("/admin/agents", json={"name": f"a-{scope}", "scope": scope},
                               headers=_bearer(ADMIN))
            if made.status_code != 200:   # a scope this host does not define
                continue
            r = client.get("/admin/posture", headers=_bearer(made.json()["token"]))
            assert r.status_code in (401, 403), scope
        assert client.get("/admin/posture", headers=_bearer(ADMIN)).status_code == 200
    finally:
        conn.close()


def test_the_sdk_version_is_capped_plain_text(tmp_path):
    _, conn, (execute, fetchone, fetchall) = _stack(tmp_path)
    try:
        _add_trace(execute, "t1", "u", NOW, sdk="1.0" + chr(10) + "x" * 100)
        shown = _posture(fetchone, fetchall)["sdk_version"]
        assert len(shown) == 40 and shown.isprintable()
    finally:
        conn.close()


def test_many_agents_are_listed_each_with_its_own_last_used(tmp_path):
    client, conn, (execute, _, _) = _stack(tmp_path)
    try:
        async def seed():
            for i in range(600):
                await execute(
                    "INSERT INTO stepstitch_agents (id, name, token_hash, scope, revoked, "
                    "created_at, created_by, last_used_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (f"agt{i}", f"n{i}", f"h{i}", "repros", False, NOW, "admin",
                     NOW - timedelta(days=i) if i % 2 else None))
        asyncio.run(seed())
        agents = {a["id"]: a for a in client.get(
            "/admin/agents", headers=_bearer(ADMIN)).json()["agents"]}
        assert len(agents) == 600
        assert agents["agt1"]["last_used"] == (NOW - timedelta(days=1)).isoformat()
        assert agents["agt599"]["last_used"] == (NOW - timedelta(days=599)).isoformat()
        assert agents["agt0"]["last_used"] is None
    finally:
        conn.close()
