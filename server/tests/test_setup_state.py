"""The Setup page's four steps are derived from what the host holds."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from stepstitch_service.github_bridge.workflow import REPRO_TEMPLATE_VERSION
from stepstitch_service.host.auth import build_auth
from stepstitch_service.host.host import build_app
from stepstitch_service.host.setup_state import setup_state

ADMIN, INGEST = "admin-secret", "ingest-secret"
READY = [{"id": "base_url", "ready": True, "blocking": True}]
BLOCKED = [{"id": "base_url", "ready": False, "blocking": True, "title": "Base URL"}]
def _newest():
    """Five minutes before NOW, taken when a test runs, never at import: a suite that runs
    for half a minute would otherwise turn "5 minutes ago" into "6"."""
    return datetime.now(timezone.utc) - timedelta(minutes=5)


def _run(*, traces=None, ci=None, agents=(), audit=(), readiness=READY):
    seen = {}
    if traces is None:
        traces = (2, _newest())

    async def fetchone(sql, params=()):
        if "stepstitch_traces" in sql:
            seen["params"] = params
            return traces
        if "stepstitch_verifications" in sql:
            return ci
        return None

    async def fetchall(sql, params=()):
        if "stepstitch_agents" in sql:
            return list(agents)
        return list(audit)

    out = asyncio.run(setup_state(
        fetchone=fetchone, fetchall=fetchall, readiness_of_newest=readiness))
    return out, seen


def _step(state, ident):
    return next(s for s in state["steps"] if s["id"] == ident)


def test_capture_done_with_count_and_age():
    s = _step(_run()[0], "capture")
    assert s["done"] and s["detail"] == "2 reports received, last 5 minutes ago"


def test_capture_not_done_without_traces():
    state, _ = _run(traces=(0, None), readiness=None)
    assert not _step(state, "capture")["done"] and state["done"] == 0


def test_demo_and_sample_traces_do_not_count_as_capture():
    _, seen = _run()
    assert {"console-sample", "demo-bank"} <= set(seen["params"])
    # ...nor init's synthetic wiring check, by both of its marks.
    assert "Synthetic first report from stepstitch init" in seen["params"]
    assert "%stepstitch-init-sample%" in seen["params"]


def test_tests_done_when_nothing_blocks():
    assert _step(_run(readiness=READY)[0], "tests")["done"]


def test_tests_not_done_names_the_blocker_in_words():
    s = _step(_run(readiness=BLOCKED)[0], "tests")
    assert not s["done"] and "running copy of your app" in s["detail"]


def test_tests_not_done_without_a_capture():
    state, _ = _run(traces=(0, None), readiness=None)
    assert not _step(state, "tests")["done"]
    assert "Capture" in _step(state, "tests")["detail"]


def test_ci_done_with_asserted_report():
    assert _step(_run(ci=(1,))[0], "ci")["done"]


def test_ci_not_done_without_report():
    s = _step(_run(ci=None)[0], "ci")
    assert not s["done"] and s["detail"] == "No CI report yet"


def test_agent_done_when_repros_agent_read_evidence():
    audit = [(json.dumps({"agent_id": "a1"}),)]
    assert _step(_run(agents=[("a1",)], audit=audit)[0], "agent")["done"]


def test_agent_not_done_for_other_agents_or_none():
    audit = [(json.dumps({"agent_id": "other"}),)]
    s = _step(_run(agents=[("a1",)], audit=audit)[0], "agent")
    assert not s["done"] and s["detail"] == "No agent has read evidence yet"
    assert not _step(_run(agents=[], audit=audit)[0], "agent")["done"]


def _client():
    async def execute(q, p=()):
        return None

    async def fetchone(q, p=()):
        return None

    async def fetchall(q, p=()):
        return []

    get_user_id, require_admin = build_auth(ADMIN, INGEST)
    app: FastAPI = build_app(get_user_id=get_user_id, require_admin=require_admin,
                             execute=execute, fetchone=fetchone, fetchall=fetchall)
    return TestClient(app)


def test_ci_workflow_download_is_the_current_template():
    r = _client().get("/admin/setup/ci-workflow",
                      headers={"Authorization": f"Bearer {ADMIN}"})
    assert r.status_code == 200
    assert r.headers["content-disposition"] == 'attachment; filename="stepstitch-repro.yml"'
    assert "yaml" in r.headers["content-type"]
    assert f"template version {REPRO_TEMPLATE_VERSION}" in r.text


def test_setup_endpoints_admin_only():
    c = _client()
    for path in ("/admin/setup", "/admin/setup/ci-workflow"):
        url = path
        assert c.get(url).status_code == 401
        assert c.get(url, headers={"Authorization": f"Bearer {INGEST}"}).status_code == 401
    ok = c.get("/admin/setup", headers={"Authorization": f"Bearer {ADMIN}"})
    assert ok.status_code == 200 and ok.json()["done"] == 0


def test_a_revoked_agent_does_not_count(tmp_path):
    """Against the real local store: a revoked repros agent's past reads do not tick the
    step; a live one's do."""
    from stepstitch_service.host.localdb import build_local_db_callables, connect_local

    conn = connect_local(tmp_path / "s.db")
    execute, fetchone, fetchall = build_local_db_callables(conn)
    now = datetime.now(timezone.utc)

    async def seed(agent_id, revoked):
        await execute(
            "INSERT INTO stepstitch_agents (id, name, token_hash, scope, revoked, created_at, "
            "created_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (agent_id, agent_id, "h-" + agent_id, "repros", revoked, now, "admin"))
        await execute(
            "INSERT INTO stepstitch_audit (id, action, actor, detail, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            ("e-" + agent_id, "stepstitch.agent_access", agent_id,
             json.dumps({"agent_id": agent_id}), now))

    async def agent_step():
        state = await setup_state(fetchone=fetchone, fetchall=fetchall,
                                  readiness_of_newest=READY)
        return _step(state, "agent")["done"]

    try:
        asyncio.run(seed("gone", True))
        assert asyncio.run(agent_step()) is False
        asyncio.run(seed("live", False))
        assert asyncio.run(agent_step()) is True
    finally:
        conn.close()
