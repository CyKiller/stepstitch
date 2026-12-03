"""Report status through the real host over the SQLite store: the reporter reads its own
report's status with the ingest credential, the operator reads any, an agent token never
does (the route is not in the agent scope table), and the read-only hosted sample answers."""
from fastapi.testclient import TestClient

from server.audit import make_db_audit
from server.auth import build_auth
from server.demo_app import build_demo_app
from server.host import build_app
from server.localdb import build_local_db_callables, connect_local

ADMIN = "admin-secret"
INGEST = "ingest-secret"
_PFX = "/api/stepstitch/v1"
_PAYLOAD = {
    "app_id": "demo",
    "footsteps": [{"timestamp": "t", "type": "api_error", "route": "/accounts/:id",
                   "label": "[masked]", "metadata": {"status": 500}}],
    "metadata": {"sdk_version": "0.4.0"},
}
LINK = {"kind": "pull_request", "label": "Fix the 500 on /accounts",
        "url": "https://git.example.com/acme/app/pull/42"}


def _bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


def _stack(tmp_path):
    conn = connect_local(tmp_path / "local.db")
    execute, fetchone, fetchall = build_local_db_callables(conn)
    get_user_id, require_admin = build_auth(ADMIN, INGEST)
    app = build_app(
        get_user_id=get_user_id, require_admin=require_admin,
        execute=execute, fetchone=fetchone, fetchall=fetchall,
        audit=make_db_audit(execute), admin_token=ADMIN, ingest_token=INGEST)
    return TestClient(app), conn


def _trace(client):
    r = client.post(f"{_PFX}/session", json=_PAYLOAD, headers=_bearer(INGEST))
    assert r.status_code == 200, r.text
    return r.json()["trace_id"]


def _agent(client, name, scope):
    r = client.post("/admin/agents", json={"name": name, "scope": scope},
                    headers=_bearer(ADMIN))
    assert r.status_code == 200, r.text
    return r.json()["token"]


def test_the_ingest_credential_reads_status_and_it_follows_the_evidence(tmp_path):
    client, conn = _stack(tmp_path)
    tid = _trace(client)
    first = client.get(f"{_PFX}/session/{tid}/status", headers=_bearer(INGEST))
    assert first.status_code == 200
    assert set(first.json()) == {"trace_id", "status", "updated_at"}
    assert first.json()["status"] == "received"

    client.post(f"{_PFX}/session/{tid}/links", json=LINK, headers=_bearer(ADMIN))
    assert client.get(f"{_PFX}/session/{tid}/status",
                      headers=_bearer(INGEST)).json()["status"] == "in_progress"

    conn.execute(
        "INSERT INTO stepstitch_verifications (id, trace_id, pre_passed, post_passed, "
        "verdict, evidence_grade, verified_by, created_at) "
        "VALUES ('v1', ?, 0, 1, 'confirmed_fixed', 'asserted', 'ci', '2099-01-01T00:00:00')",
        (tid,))
    done = client.get(f"{_PFX}/session/{tid}/status", headers=_bearer(INGEST)).json()
    assert done["status"] == "fixed"
    assert done["updated_at"].startswith("2099-01-01T00:00:00")
    conn.close()


def test_the_operator_reads_status_and_a_missing_trace_is_404(tmp_path):
    client, conn = _stack(tmp_path)
    tid = _trace(client)
    assert client.get(f"{_PFX}/session/{tid}/status",
                      headers=_bearer(ADMIN)).status_code == 200
    gone = client.get(f"{_PFX}/session/nope/status", headers=_bearer(ADMIN))
    assert gone.status_code == 404
    conn.close()


def test_no_agent_token_can_read_status_and_other_tokens_get_401(tmp_path):
    client, conn = _stack(tmp_path)
    tid = _trace(client)
    for scope in ("summaries", "repros", "drafts", "verify"):
        token = _agent(client, f"bot-{scope}", scope)
        assert client.get(f"{_PFX}/session/{tid}/status",
                          headers=_bearer(token)).status_code == 403, scope
    assert client.get(f"{_PFX}/session/{tid}/status").status_code == 401
    assert client.get(f"{_PFX}/session/{tid}/status",
                      headers=_bearer("wrong")).status_code == 401
    conn.close()


def test_the_hosted_sample_answers_read_only():
    client = TestClient(build_demo_app())
    tid = client.get(f"{_PFX}/sessions").json()["sessions"][0]["trace_id"]
    r = client.get(f"{_PFX}/session/{tid}/status")
    assert r.status_code == 200
    assert set(r.json()) == {"trace_id", "status", "updated_at"}
