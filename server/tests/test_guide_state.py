"""The guide's state is derived server-side from what the host recorded."""
from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient
from stepstitch_service.host.guide import guide_state

HEAD = "a" * 40
DEMO = {"app_id": "demo-bank"}


def _run(trace=("t1",), frozen=None, verifs=(), demo=DEMO, head=HEAD):
    async def fetchone(sql, params=()):
        if "stepstitch_traces" in sql:
            return trace
        return frozen

    async def fetchall(sql, params=()):
        return list(verifs)

    return asyncio.run(guide_state(fetchone=fetchone, fetchall=fetchall,
                                   demo=demo, repo_head=head))


def _ids(state):
    return {s["id"]: s for s in state["steps"]}


FROZEN_OK = (5, 5, "h" * 64)
FIXED = ("confirmed_fixed", HEAD, "passed", 5, 5)


def test_guide_unavailable_outside_demo():
    assert _run(demo=None) == {"available": False}


def test_bug_done_then_current_is_run():
    s = _run(frozen=None)
    assert _ids(s)["bug"]["done"] and not _ids(s)["run"]["done"]
    assert s["current"] == "run"


def test_no_trace_means_current_is_bug():
    s = _run(trace=None)
    assert not _ids(s)["bug"]["done"] and s["current"] == "bug"


def test_run_done_then_current_is_fix():
    s = _run(frozen=FROZEN_OK)
    assert _ids(s)["run"]["done"] and _ids(s)["run"]["detail"] == "Failed 5 of 5"
    assert s["current"] == "fix"


def test_four_of_five_red_is_not_done():
    s = _run(frozen=(5, 4, "h" * 64))
    assert not _ids(s)["run"]["done"] and s["current"] == "run"


def test_run_needs_held_out_hash():
    assert not _ids(_run(frozen=(5, 5, None)))["run"]["done"]


def test_null_referee_columns_are_not_done():
    for frozen in [(None, None, None), (None, 5, "h"), (5, None, "h")]:
        s = _run(frozen=frozen)
        assert not _ids(s)["run"]["done"] and s["current"] == "run"


def test_fix_done_then_current_is_proof():
    s = _run(frozen=FROZEN_OK, verifs=[FIXED])
    assert _ids(s)["fix"]["done"]
    assert _ids(s)["fix"]["detail"] == "Passed 5 of 5. Hidden check passed."
    assert not _ids(s)["proof"]["done"] and s["current"] == "proof"


def test_fix_needs_held_out_passed():
    for held in ("failed", "not_applicable", None):
        s = _run(frozen=FROZEN_OK,
                 verifs=[("confirmed_fixed", HEAD, held, 5, 5)])
        assert not _ids(s)["fix"]["done"] and s["current"] == "fix"


def test_fix_needs_matching_head_and_verdict():
    assert not _ids(_run(frozen=FROZEN_OK, verifs=[
        ("confirmed_fixed", "b" * 40, "passed", 5, 5)]))["fix"]["done"]
    assert not _ids(_run(frozen=FROZEN_OK, verifs=[
        ("still_failing", HEAD, "passed", 5, 5)]))["fix"]["done"]
    assert not _ids(_run(frozen=FROZEN_OK, verifs=[FIXED], head=None))["fix"]["done"]


def test_fix_with_null_run_counts_still_done():
    s = _run(frozen=FROZEN_OK, verifs=[("confirmed_fixed", HEAD, "passed", None, None)])
    assert _ids(s)["fix"]["done"]


def _app(tmp_path):
    from server.audit import make_db_audit
    from server.auth import build_auth
    from server.host import build_app
    from server.localdb import build_local_db_callables, connect_local

    conn = connect_local(tmp_path / "local.db")
    get_user_id, require_admin = build_auth("admin-secret", "ingest-secret")
    execute, fetchone, fetchall = build_local_db_callables(conn)
    return build_app(
        get_user_id=get_user_id, require_admin=require_admin, execute=execute,
        fetchone=fetchone, fetchall=fetchall, audit=make_db_audit(execute),
        admin_token="admin-secret", ingest_token="ingest-secret", local_mode=True,
        base_url="http://127.0.0.1:4321")


def test_guide_endpoint_unavailable_outside_demo_and_admin_only(tmp_path):
    client = TestClient(_app(tmp_path))
    assert client.get("/admin/guide").status_code in (401, 403)
    r = client.get("/admin/guide", headers={"Authorization": "Bearer admin-secret"})
    assert r.status_code == 200 and r.json() == {"available": False}


def test_guide_names_its_trace_so_the_console_can_act_on_it():
    # Steps 2 and 3 freeze and verify this trace; the console must not guess which one.
    assert _run(frozen=None)["trace_id"] == "t1"
    assert _run(trace=None)["trace_id"] is None


def test_guide_endpoint_in_demo_names_the_folder_holding_the_policy(tmp_path):
    # Step 4 tells the person where proof-policy.json is, so the offline check can run.
    app = _app(tmp_path)
    app.state.demo = True
    app.state.demo_store_dir = tmp_path
    app.state.demo_repo_root = tmp_path / "demo-bank"   # not a repo: HEAD reads as None
    client = TestClient(app)
    body = client.get("/admin/guide",
                      headers={"Authorization": "Bearer admin-secret"}).json()
    assert body["available"] is True
    assert body["folder"] == str(tmp_path)
    assert body["trace_id"] is None


def test_guide_endpoint_reads_the_demo_repo_head(tmp_path, monkeypatch):
    # Regression: the endpoint called Path() without importing it, so the HEAD read always
    # raised, was swallowed, and step 3 ("fix") could never be done in a real demo.
    import stepstitch_service.host.guide as guide_mod
    from stepstitch_service.host.demo_bank.repo import ensure_demo_repo, head_sha

    root = tmp_path / "demo-bank"
    ensure_demo_repo(root)
    seen = {}

    async def fake_state(**kw):
        seen.update(kw)
        return {"available": True, "steps": [], "current": "bug", "trace_id": None}

    monkeypatch.setattr(guide_mod, "guide_state", fake_state)
    app = _app(tmp_path)
    app.state.demo = True
    app.state.demo_store_dir = tmp_path
    app.state.demo_repo_root = root
    TestClient(app).get("/admin/guide", headers={"Authorization": "Bearer admin-secret"})
    assert seen["repo_head"] == head_sha(root)


def test_blockers_endpoint_is_admin_only_and_returns_the_table(tmp_path):
    client = TestClient(_app(tmp_path))
    assert client.get("/admin/blockers").status_code in (401, 403)
    r = client.get("/admin/blockers", headers={"Authorization": "Bearer admin-secret"})
    assert r.status_code == 200
    assert set(r.json()["blockers"]) >= {"base_url", "route_params", "input_values",
                                         "auth", "browser", "npx_missing"}
