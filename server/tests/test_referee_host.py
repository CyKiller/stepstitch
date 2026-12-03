"""The referee on the real host: five unanimous runs, and a held-out test no agent sees.

The decisions are unit-tested in service/tests/test_referee.py. These tests pin what the
host does with them: what it runs, what it stores, what it returns, and above all that
the held-out test never leaves the host.
"""
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from stepstitch_service.runner import ReproductionResult, RunAttempt

from server.audit import make_db_audit
from server.auth import build_auth
from server.host import build_app
from server.localdb import build_local_db_callables, connect_local

ADMIN = "admin-secret"
INGEST = "ingest-secret"
_PFX = "/api/stepstitch/v1"
_PAYLOAD = {
    "app_id": "tiny-transfer",
    "footsteps": [
        {"timestamp": "2026-07-30T12:00:00Z", "type": "navigation", "route": "/transfer",
         "label": "[masked]"},
        {"timestamp": "2026-07-30T12:00:02Z", "type": "exception", "route": "/transfer",
         "label": "[masked]", "metadata": {"error_type": "TypeError"}},
    ],
    "metadata": {"sdk_version": "0.8.0"},
}
RED = "  1) repro.spec.ts:12:3\n    Error: the reported TypeError must not reproduce\n"
HELD_OUT_MARK = "heldOutServerErrors"
FIXED_COMMIT = "c" * 40


def _client(tmp_path):
    conn = connect_local(tmp_path / "local.db")
    get_user_id, require_admin = build_auth(ADMIN, INGEST)
    execute, fetchone, fetchall = build_local_db_callables(conn)
    app: FastAPI = build_app(
        get_user_id=get_user_id, require_admin=require_admin,
        execute=execute, fetchone=fetchone, fetchall=fetchall,
        audit=make_db_audit(execute), admin_token=ADMIN, ingest_token=INGEST,
        local_mode=True, base_url="http://127.0.0.1:4321",
    )
    client = TestClient(app)
    trace = client.post(f"{_PFX}/session", json=_PAYLOAD,
                        headers={"Authorization": f"Bearer {INGEST}"}).json()["trace_id"]
    return client, conn, trace


def _admin():
    return {"Authorization": f"Bearer {ADMIN}"}


def _result(verdict, n=5, *, sha="a" * 64):
    passed = verdict == "not_reproduced"
    return ReproductionResult(
        verdict=verdict, session_id="s", script_sha256=sha,
        runs=[RunAttempt(index=i, exit_code=0 if passed else 1, passed=passed,
                         timed_out=False, duration_seconds=1.0,
                         transcript="" if passed else RED) for i in range(n)],
        detail=f"runner said {verdict}", execution_envelope_sha256="e" * 64,
        execution_envelope={"browser": "chromium", "envelope_schema_version": 3},
    )


def _runner(visible, held):
    """A fake runner that answers differently for the visible and the held-out script."""
    calls = []

    def run(**kwargs):
        calls.append(kwargs)
        return held if HELD_OUT_MARK in kwargs["script"] else visible
    return run, calls


def _freeze(client, trace, visible, held):
    run, calls = _runner(visible, held)
    with patch("stepstitch_service.runner.run_reproduction", side_effect=run):
        body = client.post(f"/admin/session/{trace}/freeze", json={},
                           headers=_admin()).json()
    return body, calls


def test_freeze_runs_both_tests_five_times_and_stores_the_counts(tmp_path):
    client, conn, trace = _client(tmp_path)
    try:
        body, calls = _freeze(client, trace, _result("reproduced"), _result("reproduced"))
        assert [c["runs"] for c in calls] == [5, 5]
        assert HELD_OUT_MARK not in calls[0]["script"] and HELD_OUT_MARK in calls[1]["script"]
        assert body["ready_for_agent"] is True
        assert body["confidence"] == {"runs": 5, "failed": 5, "unanimous": True}
        assert body["held_out"] == "armed"
        row = conn.execute(
            "SELECT red_runs, red_failures, held_out_sha256, held_out_red_verdict, "
            "held_out_script FROM stepstitch_frozen_repros WHERE trace_id = ?",
            (trace,)).fetchone()
        assert row[0] == 5 and row[1] == 5 and len(row[2]) == 64
        assert row[3] == "reproduced" and HELD_OUT_MARK in row[4]
    finally:
        conn.close()


def _dead_app_result(n=5):
    from stepstitch_service.runner import classify_run
    text = "Error: page.goto: net::ERR_CONNECTION_REFUSED at http://127.0.0.1:4321\n  1 failed\n"
    passed, errored, detail = classify_run(1, text, "http://127.0.0.1:4321")
    return ReproductionResult(
        verdict="inconclusive", session_id="s", script_sha256="a" * 64,
        runs=[RunAttempt(index=i, exit_code=1, passed=passed, timed_out=False,
                         duration_seconds=1.0, transcript=text, errored=errored,
                         error_detail=detail) for i in range(n)],
        detail=f"the reproduction never ran, so nothing was learned about the application: "
               f"{detail}",
        execution_envelope_sha256="e" * 64,
        execution_envelope={"browser": "chromium", "envelope_schema_version": 3},
    )


def test_a_dead_app_is_never_frozen_as_a_red_baseline(tmp_path):
    client, conn, trace = _client(tmp_path)
    try:
        body, calls = _freeze(client, trace, _dead_app_result(), _dead_app_result())
        assert body["ready_for_agent"] is False
        assert "Couldn't reach the app" in body["detail"]
        assert body["confidence"]["unanimous"] is False
        assert body["confidence"]["failed"] == 0
        assert len(calls) == 1   # no held-out run against an app that is not there
        row = conn.execute(
            "SELECT red_verdict, red_failures FROM stepstitch_frozen_repros "
            "WHERE trace_id = ?", (trace,)).fetchone()
        assert row is not None, "the inconclusive baseline is stored, not dropped"
        assert row[0] == "inconclusive" and row[1] == 0
    finally:
        conn.close()


def test_a_caller_cannot_ask_for_fewer_runs(tmp_path):
    client, conn, trace = _client(tmp_path)
    try:
        run, calls = _runner(_result("reproduced"), _result("reproduced"))
        with patch("stepstitch_service.runner.run_reproduction", side_effect=run):
            client.post(f"/admin/session/{trace}/freeze", json={"runs": 1}, headers=_admin())
        assert all(c["runs"] >= 5 for c in calls)
    finally:
        conn.close()


def test_a_failure_seen_in_fewer_than_five_runs_is_not_handed_to_an_agent(tmp_path):
    client, conn, trace = _client(tmp_path)
    try:
        body, _ = _freeze(client, trace, _result("reproduced", n=1), _result("reproduced"))
        assert body["ready_for_agent"] is False
        assert body["confidence"]["unanimous"] is False
        assert "5" in body["detail"]
    finally:
        conn.close()


def test_a_held_out_test_that_did_not_catch_the_failure_is_not_armed(tmp_path):
    client, conn, trace = _client(tmp_path)
    try:
        body, _ = _freeze(client, trace, _result("reproduced"), _result("not_reproduced"))
        assert body["held_out"] == "not_applicable"
        assert body["ready_for_agent"] is True   # the visible test still stands alone
    finally:
        conn.close()


def test_the_held_out_test_never_leaves_the_host(tmp_path):
    client, conn, trace = _client(tmp_path)
    try:
        body, _ = _freeze(client, trace, _result("reproduced"), _result("reproduced"))
        assert HELD_OUT_MARK not in str(body)
        held_sha = conn.execute("SELECT held_out_sha256 FROM stepstitch_frozen_repros "
                                "WHERE trace_id = ?", (trace,)).fetchone()[0]
        for path in (f"{_PFX}/session/{trace}/agent-packet",
                     f"{_PFX}/session/{trace}/playwright",
                     f"{_PFX}/session/{trace}/minimal-repro"):
            text = client.get(path, headers=_admin()).text
            assert HELD_OUT_MARK not in text, path
            assert held_sha not in text, path
    finally:
        conn.close()


def test_the_agent_packet_says_a_held_out_check_exists_without_showing_it(tmp_path):
    client, conn, trace = _client(tmp_path)
    try:
        _freeze(client, trace, _result("reproduced"), _result("reproduced"))
        packet = client.get(f"{_PFX}/session/{trace}/agent-packet", headers=_admin()).json()
        text = str(packet)
        assert "hidden check" in text and "5" in text
    finally:
        conn.close()


def _verify(client, trace, visible, held, **extra):
    run, calls = _runner(visible, held)
    with patch("stepstitch_service.runner.run_reproduction", side_effect=run):
        body = client.post(f"/admin/session/{trace}/verify-fix",
                           json={"fixed_commit": FIXED_COMMIT, **extra},
                           headers=_admin()).json()
    return body, calls


def test_a_fix_the_held_out_test_rejects_is_never_confirmed(tmp_path):
    client, conn, trace = _client(tmp_path)
    try:
        _freeze(client, trace, _result("reproduced"), _result("reproduced"))
        body, calls = _verify(client, trace, _result("not_reproduced"), _result("reproduced"))
        assert body["verdict"] == "held_out_failed"
        assert body["held_out"] == "failed"
        held_sha = conn.execute("SELECT held_out_sha256 FROM stepstitch_frozen_repros "
                                "WHERE trace_id = ?", (trace,)).fetchone()[0]
        assert calls[1]["expected_sha256"] == held_sha   # its bytes are pinned too
        assert HELD_OUT_MARK not in str(body)
        assert conn.execute("SELECT COUNT(*) FROM stepstitch_verifications "
                            "WHERE trace_id = ?", (trace,)).fetchone()[0] == 0
    finally:
        conn.close()


def test_a_fix_both_tests_accept_is_confirmed_with_its_evidence(tmp_path):
    client, conn, trace = _client(tmp_path)
    try:
        _freeze(client, trace, _result("reproduced"), _result("reproduced"))
        body, calls = _verify(client, trace, _result("not_reproduced"),
                              _result("not_reproduced"))
        assert body["verdict"] == "fixed" and body["held_out"] == "passed"
        assert [c["runs"] for c in calls] == [5, 5]
        assert body["confidence"] == {"runs": 5, "passed": 5, "unanimous": True}
        row = conn.execute("SELECT verdict, runs, runs_passed, held_out_result "
                           "FROM stepstitch_verifications WHERE trace_id = ?",
                           (trace,)).fetchone()
        assert tuple(row) == ("confirmed_fixed", 5, 5, "passed")
    finally:
        conn.close()


def test_a_session_frozen_before_the_referee_is_judged_by_the_visible_test(tmp_path):
    client, conn, trace = _client(tmp_path)
    try:
        _freeze(client, trace, _result("reproduced"), _result("reproduced"))
        conn.execute("UPDATE stepstitch_frozen_repros SET held_out_script = NULL, "
                     "held_out_sha256 = NULL, held_out_red_verdict = NULL, red_runs = NULL, "
                     "red_failures = NULL WHERE trace_id = ?", (trace,))
        conn.commit()
        body, calls = _verify(client, trace, _result("not_reproduced"),
                              _result("reproduced"))
        assert body["verdict"] == "fixed" and body["held_out"] == "not_applicable"
        assert len(calls) == 1   # nothing hidden to run
    finally:
        conn.close()


def test_the_proof_states_how_much_evidence_the_verdict_rests_on(tmp_path):
    client, conn, trace = _client(tmp_path)
    try:
        _freeze(client, trace, _result("reproduced"), _result("reproduced"))
        _verify(client, trace, _result("not_reproduced"), _result("not_reproduced"))
        doc = client.get(f"{_PFX}/session/{trace}/fixproof", headers=_admin()).json()
        referee = doc["fixproof"]["statement"]["predicate"]["referee"]
        assert referee == {"red_runs": 5, "red_failures": 5, "runs": 5, "runs_passed": 5,
                           "held_out": "passed"}
    finally:
        conn.close()
