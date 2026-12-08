"""Trace links through the real host over the SQLite store.

Covers what the in-memory router tests cannot: the agent scope table end to end (a registered
token, not a hand-built actor), the per-trace rule for the CI credential, the outbound guard
on what an agent reads back, an older local store gaining the new table, and the read-only
hosted sample.
"""
import sqlite3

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
    client = TestClient(app)
    return client, conn


def _trace(client):
    r = client.post(f"{_PFX}/session", json=_PAYLOAD, headers=_bearer(INGEST))
    assert r.status_code == 200, r.text
    return r.json()["trace_id"]


def _agent(client, name, scope):
    r = client.post("/admin/agents", json={"name": name, "scope": scope},
                    headers=_bearer(ADMIN))
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _verified(conn, trace_id, by):
    conn.execute(
        "INSERT INTO stepstitch_verifications (id, trace_id, pre_passed, post_passed, "
        "verdict, evidence_grade, verified_by, created_at) "
        "VALUES (?, ?, 1, 1, 'confirmed_fixed', 'asserted', ?, '2026-12-03T09:00:00')",
        (f"v-{trace_id}-{by}", trace_id, by))


def test_ci_token_links_only_traces_it_verified(tmp_path):
    client, conn = _stack(tmp_path)
    mine, theirs = _trace(client), _trace(client)
    token = _agent(client, "ci-bot", "verify")
    _verified(conn, mine, "agent:ci-bot")
    _verified(conn, theirs, "agent:other-bot")

    ok = client.post(f"{_PFX}/session/{mine}/links", json=LINK, headers=_bearer(token))
    assert ok.status_code == 200, ok.text
    assert ok.json()["link"]["created_by"] == "agent:ci-bot"
    assert client.post(f"{_PFX}/session/{theirs}/links", json=LINK,
                       headers=_bearer(token)).status_code == 403
    done = client.put(f"{_PFX}/links/{ok.json()['link']['id']}",
                      json={"status": "claimed_fixed"}, headers=_bearer(token))
    assert done.status_code == 200 and done.json()["link"]["status"] == "claimed_fixed"
    # CI writes links; the scope table does not let it browse them.
    assert client.get(f"{_PFX}/session/{mine}/links",
                      headers=_bearer(token)).status_code == 403
    conn.close()


def test_repros_agent_can_read_but_not_write(tmp_path):
    client, conn = _stack(tmp_path)
    tid = _trace(client)
    admin_link = client.post(f"{_PFX}/session/{tid}/links", json=LINK,
                             headers=_bearer(ADMIN))
    assert admin_link.status_code == 200
    token = _agent(client, "reader", "repros")
    got = client.get(f"{_PFX}/session/{tid}/links", headers=_bearer(token))
    assert got.status_code == 200 and len(got.json()["links"]) == 1
    assert client.post(f"{_PFX}/session/{tid}/links", json=LINK,
                       headers=_bearer(token)).status_code == 403
    assert client.put(f"{_PFX}/links/{admin_link.json()['link']['id']}",
                      json={"status": "closed"}, headers=_bearer(token)).status_code == 403
    summaries = _agent(client, "skim", "summaries")
    assert client.get(f"{_PFX}/session/{tid}/links",
                      headers=_bearer(summaries)).status_code == 403
    conn.close()


def test_what_a_repros_agent_receives_passes_the_outbound_guard(tmp_path):
    client, conn = _stack(tmp_path)
    tid = _trace(client)
    client.post(f"{_PFX}/session/{tid}/links", json=LINK, headers=_bearer(ADMIN))
    client.post(f"{_PFX}/session/{tid}/links", headers=_bearer(ADMIN), json={
        "kind": "ticket", "label": "Ask jane.doe@example.com about card 4111 1111 1111 1111",
        "url": "https://tracker.example.com/T-1?email=jane.doe@example.com"})
    token = _agent(client, "reader", "repros")
    body = client.get(f"{_PFX}/session/{tid}/links", headers=_bearer(token)).json()
    by_kind = {link["kind"]: link for link in body["links"]}
    # Ordinary links arrive intact: a PR URL is not sensitive.
    assert by_kind["pull_request"]["url"] == LINK["url"]
    assert by_kind["pull_request"]["label"] == LINK["label"]
    # Personal data typed into a label or URL does not reach an agent.
    assert "jane.doe@example.com" not in str(by_kind["ticket"])
    assert "4111 1111 1111 1111" not in str(by_kind["ticket"])
    assert "_egress" in body and "_provenance" in body
    # The operator still sees exactly what was stored.
    admin_body = client.get(f"{_PFX}/session/{tid}/links", headers=_bearer(ADMIN)).json()
    assert any("jane.doe@example.com" in link["url"] for link in admin_body["links"])
    conn.close()


def test_link_writes_are_audited(tmp_path):
    client, conn = _stack(tmp_path)
    tid = _trace(client)
    link = client.post(f"{_PFX}/session/{tid}/links", json=LINK,
                       headers=_bearer(ADMIN)).json()["link"]
    client.put(f"{_PFX}/links/{link['id']}", json={"label": "Fix landed"},
               headers=_bearer(ADMIN))
    entries = client.get(f"{_PFX}/audit", headers=_bearer(ADMIN)).json()["entries"]
    actions = {e["action"] for e in entries}
    assert {"stepstitch.link_created", "stepstitch.link_updated"} <= actions
    conn.close()


def test_a_store_made_before_links_gains_the_table(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE stepstitch_traces (id TEXT PRIMARY KEY, app_id TEXT NOT NULL, "
                "user_id TEXT NOT NULL, footsteps TEXT NOT NULL, trace_metadata TEXT NOT NULL, "
                "created_at TIMESTAMPTZ NOT NULL)")
    old.commit()
    old.close()
    conn = connect_local(path)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(stepstitch_trace_links)")}
    assert cols == {"id", "trace_id", "kind", "label", "url", "status", "created_by",
                    "created_at", "updated_at"}
    conn.close()


def test_the_hosted_sample_lists_its_recorded_links_and_refuses_writes():
    client = TestClient(build_demo_app())
    claimed = client.get(f"{_PFX}/session/trc_demo_statement_reproduced/links").json()["links"]
    assert [(link["kind"], link["status"]) for link in claimed] == [
        ("pull_request", "claimed_fixed")]
    assert client.get(f"{_PFX}/session/trc_demo_card_untriaged/links").json() == {"links": []}
    tid = "trc_demo_statement_reproduced"
    assert client.post(f"{_PFX}/session/{tid}/links", json=LINK).status_code == 403
    assert client.put(f"{_PFX}/links/x", json={"status": "closed"}).status_code == 403


def test_erasing_a_user_deletes_the_links_of_their_reports_and_no_others(tmp_path):
    client, conn = _stack(tmp_path)
    try:
        tid = _trace(client)
        other = "kept-trace"
        conn.execute(
            "INSERT INTO stepstitch_traces (id, app_id, user_id, footsteps, trace_metadata, "
            "created_at) VALUES (?, 'demo', 'someone-else', '[]', '{}', "
            "'2026-12-03T09:00:00+00:00')", (other,))
        for trace in (tid, tid, other):
            assert client.post(f"{_PFX}/session/{trace}/links", json=LINK,
                               headers=_bearer(ADMIN)).status_code == 200
        user = conn.execute("SELECT user_id FROM stepstitch_traces WHERE id = ?",
                            (tid,)).fetchone()[0]
        assert client.delete(f"{_PFX}/session/by-user/{user}",
                             headers=_bearer(ADMIN)).status_code == 200
        left = conn.execute("SELECT trace_id FROM stepstitch_trace_links").fetchall()
        assert left == [(other,)]
    finally:
        conn.close()


def test_a_second_active_agent_may_not_take_a_name_in_use(tmp_path):
    # CI's right to link a trace is keyed by its agent name, so a duplicate active name
    # would let the second token link traces only the first verified.
    client, conn = _stack(tmp_path)
    try:
        first = client.post("/admin/agents", json={"name": "ci", "scope": "verify"},
                            headers=_bearer(ADMIN))
        assert first.status_code == 200
        dup = client.post("/admin/agents", json={"name": " ci ", "scope": "verify"},
                          headers=_bearer(ADMIN))
        assert dup.status_code == 409
        assert client.post(f"/admin/agents/{first.json()['id']}/revoke",
                           headers=_bearer(ADMIN)).status_code == 200
        again = client.post("/admin/agents", json={"name": "ci", "scope": "verify"},
                            headers=_bearer(ADMIN))
        assert again.status_code == 200          # a revoked agent's name is free again
    finally:
        conn.close()
