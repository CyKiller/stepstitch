"""The events feed through the real host over the SQLite store.

Covers what the in-memory router tests cannot: the agent scope table end to end (a
registered token, not a hand-built actor), the outbound guard, and the read-only hosted
sample.
"""
import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from stepstitch_service.events import EVENT_TYPES, SETTLE_SECONDS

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
LINK = {"kind": "pull_request", "label": "Fix the 500 for jane.doe@example.com",
        "url": "https://git.example.com/acme/app/pull/42"}


def _bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


def _after_the_settle_wait():
    """The feed hands out an event once it is SETTLE_SECONDS old. These tests read right
    after writing, so the host's clock reads a moment past that wait."""
    return datetime.now(timezone.utc) + timedelta(seconds=SETTLE_SECONDS + 1)


def _stack(tmp_path):
    conn = connect_local(tmp_path / "local.db")
    execute, fetchone, fetchall = build_local_db_callables(conn)
    get_user_id, require_admin = build_auth(ADMIN, INGEST)
    app = build_app(
        get_user_id=get_user_id, require_admin=require_admin,
        execute=execute, fetchone=fetchone, fetchall=fetchall,
        audit=make_db_audit(execute), admin_token=ADMIN, ingest_token=INGEST,
        clock=_after_the_settle_wait)
    return TestClient(app), conn


def _agent(client, name, scope):
    r = client.post("/admin/agents", json={"name": name, "scope": scope},
                    headers=_bearer(ADMIN))
    assert r.status_code == 200, r.text
    return r.json()["token"]


def test_repros_agent_can_read_events_and_none_can_write(tmp_path):
    client, conn = _stack(tmp_path)
    tid = client.post(f"{_PFX}/session", json=_PAYLOAD,
                      headers=_bearer(INGEST)).json()["trace_id"]
    assert client.post(f"{_PFX}/session/{tid}/links", json=LINK,
                       headers=_bearer(ADMIN)).status_code == 200
    token = _agent(client, "reader", "repros")
    got = client.get(f"{_PFX}/events", headers=_bearer(token))
    assert got.status_code == 200, got.text
    body = got.json()
    assert [e["type"] for e in body["events"]] == ["report.received", "link.updated"]
    assert body["next"]
    # What the agent sees names no report text, label or URL, and passes the outbound guard.
    assert "jane.doe" not in json.dumps(body) and "git.example.com" not in json.dumps(body)
    assert "_egress" in body and "_provenance" in body
    # The operator reads the same feed.
    admin = client.get(f"{_PFX}/events", headers=_bearer(ADMIN)).json()
    assert [e["id"] for e in admin["events"]] == [e["id"] for e in body["events"]]
    # Nothing writes to it, for any scope or method.
    for method in ("post", "put", "patch", "delete"):
        r = getattr(client, method)(f"{_PFX}/events", headers=_bearer(token))
        assert r.status_code in (403, 405), (method, r.status_code)
    for scope in ("summaries", "verify"):       # below repros, and off the ladder
        t = _agent(client, f"other-{scope}", scope)
        assert client.get(f"{_PFX}/events", headers=_bearer(t)).status_code == 403
    drafts = _agent(client, "drafter", "drafts")   # above repros on the ladder
    assert client.get(f"{_PFX}/events", headers=_bearer(drafts)).status_code == 200
    assert client.get(f"{_PFX}/events").status_code in (401, 403)
    conn.close()


def test_a_bad_cursor_is_a_400_for_an_agent_too(tmp_path):
    client, conn = _stack(tmp_path)
    token = _agent(client, "reader", "repros")
    r = client.get(f"{_PFX}/events", params={"after": "nonsense"}, headers=_bearer(token))
    assert r.status_code == 400
    conn.close()


def test_a_repros_agent_pages_the_whole_feed_with_next(tmp_path):
    """The outbound guard used to rewrite ``next`` to ``[redacted:high_entropy]``, and the
    host refused it back as ``after`` with a 400: an agent could read one page, never two."""
    client, conn = _stack(tmp_path)
    for _ in range(5):
        assert client.post(f"{_PFX}/session", json=_PAYLOAD,
                           headers=_bearer(INGEST)).status_code == 200
    token = _agent(client, "reader", "repros")
    whole = client.get(f"{_PFX}/events", params={"limit": 200},
                       headers=_bearer(ADMIN)).json()["events"]
    assert len(whole) == 5
    seen, cursor, pages = [], None, 0
    while True:
        params = {"limit": 2, **({"after": cursor} if cursor else {})}
        r = client.get(f"{_PFX}/events", params=params, headers=_bearer(token))
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["_egress"]["kinds"] == {}, body["_egress"]
        pages += 1
        if not body["events"]:
            assert body["next"] is None
            break
        assert body["next"] and "redacted" not in body["next"]
        seen += [e["id"] for e in body["events"]]
        cursor = body["next"]
        assert pages < 10, "paging did not end"
    assert seen == [e["id"] for e in whole]          # every event, once, in order
    assert pages == 4                                 # 2 + 2 + 1, then the empty page
    conn.close()


_HIGH_ENTROPY = "Kq8vZ2mXr4TnB7wLp3YsHd9FcJ6gA1eU"


def test_a_high_entropy_value_an_agent_reads_is_still_redacted(tmp_path):
    """Letting the cursor through opened no hole: the same guard still redacts a
    high-entropy token in a stored value an agent reads."""
    client, conn = _stack(tmp_path)
    tid = client.post(f"{_PFX}/session", json=_PAYLOAD,
                      headers=_bearer(INGEST)).json()["trace_id"]
    footsteps = [{"timestamp": "t", "type": "click", "route": "/accounts/:id",
                  "target": "#send", "label": f"Send with key {_HIGH_ENTROPY}"}]
    conn.execute("UPDATE stepstitch_traces SET footsteps = ? WHERE id = ?",
                 (json.dumps(footsteps), tid))
    token = _agent(client, "reader", "repros")
    r = client.get(f"{_PFX}/session/{tid}/playwright", headers=_bearer(token))
    assert r.status_code == 200, r.text
    assert _HIGH_ENTROPY not in r.text
    assert r.json()["_egress"]["kinds"].get("high_entropy", 0) >= 1, r.json()["_egress"]
    conn.close()


def test_the_hosted_sample_feed_is_recorded_events_with_ids_and_times_only(tmp_path):
    client = TestClient(build_demo_app())
    r = client.get(f"{_PFX}/events")
    assert r.status_code == 200, r.text
    events = r.json()["events"]
    assert events
    kinds = {e["type"] for e in events}
    assert {"report.received", "fix.claimed", "fix.verified", "link.updated"} <= kinds
    assert kinds <= set(EVENT_TYPES)
    allowed = {"id", "type", "at", "trace_id", "app_id", "stage", "status", "link_id"}
    for event in events:
        assert set(event) <= allowed, sorted(set(event) - allowed)
        assert event["trace_id"].startswith("trc_demo_")


def test_an_agent_read_of_the_feed_is_audited_under_the_agent(tmp_path):
    client, conn = _stack(tmp_path)
    client.post(f"{_PFX}/session", json=_PAYLOAD, headers=_bearer(INGEST))
    token = _agent(client, "reader", "repros")
    assert client.get(f"{_PFX}/events", headers=_bearer(token)).status_code == 200
    rows = conn.execute(
        "SELECT actor, detail FROM stepstitch_audit WHERE action = 'stepstitch.events_read'"
    ).fetchall()
    assert [(r[0], json.loads(r[1])) for r in rows] == [
        ("agent:reader", {"after": False, "count": 1})]
    conn.close()
