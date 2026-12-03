"""Links from a failure to its tickets and pull requests.

Validation (``links.validate_link``) and the three routes, over an in-memory store. How an
agent token reaches these routes (scope table, outbound guard) is proved against the real
host in ``server/tests/test_links_host.py``.
"""
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from stepstitch_service import create_stepstitch_router, generate_playwright_test
from stepstitch_service.links import KINDS, STATUSES, LinkError, validate_link

_PFX = "/api/stepstitch/v1"
GOOD = {"kind": "pull_request", "label": "Fix the 500 on /accounts",
        "url": "https://git.example.com/acme/app/pull/42"}


# --- validation ---------------------------------------------------------------------------

def test_the_vocabularies_are_the_documented_ones():
    assert KINDS == ("pull_request", "ticket", "ci_run", "other")
    assert STATUSES == ("open", "claimed_fixed", "closed")


@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "data:text/html,x", "ftp://x", "//x", "", "https://",
    "https:///path", "http://user:pw@host/x", "https://ho st/x", "https://[::1/x",
    "https://host:99999999/x", "https://host/" + "a" * 2000,
])
def test_link_urls_must_be_http_or_https(url):
    with pytest.raises(LinkError):
        validate_link({"label": "x", "url": url})


def test_a_plain_https_url_is_kept_as_given():
    out = validate_link(GOOD)
    assert out == {**GOOD, "status": "open"}
    assert validate_link({"label": "t", "url": "http://tracker.example.com/T-1"})["kind"] == "other"


@pytest.mark.parametrize("label", ["", "   ", "x" * 121, None, 5])
def test_a_bad_label_is_refused(label):
    with pytest.raises(LinkError):
        validate_link({"label": label, "url": "https://a.example.com"})


def test_label_bounds_are_inclusive():
    assert validate_link({"label": "x" * 120, "url": "https://a.example.com"})
    assert validate_link({"label": "x", "url": "https://a.example.com"})


def test_kind_and_status_must_be_known():
    with pytest.raises(LinkError):
        validate_link({**GOOD, "kind": "carrier_pigeon"})
    with pytest.raises(LinkError):
        validate_link({**GOOD, "status": "merged"})


def test_a_partial_update_needs_one_field_and_cannot_change_kind():
    assert validate_link({"status": "closed"}, partial=True) == {"status": "closed"}
    with pytest.raises(LinkError):
        validate_link({}, partial=True)
    with pytest.raises(LinkError):
        validate_link({"kind": "ticket"}, partial=True)


# --- routes -------------------------------------------------------------------------------

class LinkDB:
    """Holds traces, verifications, links and audit rows; speaks only the router's SQL."""

    def __init__(self, traces=("t1", "t2")):
        self.traces = set(traces)
        self.verifications = []          # (trace_id, verified_by)
        self.links = {}                  # id -> list in column order
        self.audit_rows = []
        self.tick = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)

    async def execute(self, query, params=()):
        q = " ".join(query.split())
        if q.startswith("INSERT INTO stepstitch_audit"):
            self.audit_rows.append(params)
        elif q.startswith("INSERT INTO stepstitch_trace_links"):
            self.links[params[0]] = list(params)
        elif q.startswith("UPDATE stepstitch_trace_links SET"):
            names = [a.split(" = ")[0] for a in q.split(" SET ")[1].split(" WHERE")[0].split(", ")]
            row = self.links[params[-1]]
            cols = ["id", "trace_id", "kind", "label", "url", "status", "created_by",
                    "created_at", "updated_at"]
            for name, value in zip(names, params):
                row[cols.index(name)] = value
        else:
            raise AssertionError(f"unexpected write: {q}")

    async def fetchone(self, query, params=()):
        q = " ".join(query.split())
        if q.startswith("SELECT footsteps FROM stepstitch_traces"):
            return ("[]",) if params[0] in self.traces else None
        if q.startswith("SELECT id FROM stepstitch_verifications"):
            return ("v",) if tuple(params) in self.verifications else None
        if "FROM stepstitch_trace_links WHERE id = ?" in q:
            row = self.links.get(params[0])
            return tuple(row) if row else None
        raise AssertionError(f"unexpected read: {q}")

    async def fetchall(self, query, params=()):
        q = " ".join(query.split())
        if "FROM stepstitch_trace_links WHERE trace_id = ?" in q:
            rows = [r for r in self.links.values() if r[1] == params[0]]
            return [tuple(r) for r in sorted(rows, key=lambda r: r[7], reverse=True)]
        raise AssertionError(f"unexpected read: {q}")


def _client(actor=None, db=None):
    db = db or LinkDB()
    holder = {"actor": actor or {"user_id": "admin-1"}}

    async def audit(action, who, detail):
        await db.execute(
            "INSERT INTO stepstitch_audit (id, action, actor, detail, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), action, who, json.dumps(detail), datetime.now(timezone.utc)))

    router = create_stepstitch_router(
        get_user_id=lambda: "user-1", require_admin=lambda: holder["actor"],
        execute=db.execute, fetchone=db.fetchone, fetchall=db.fetchall,
        audit=audit, generate_playwright_test=generate_playwright_test)
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app), db, holder


def test_admin_can_link_any_trace():
    client, db, _ = _client()
    for trace in ("t1", "t2"):
        r = client.post(f"{_PFX}/session/{trace}/links", json=GOOD)
        assert r.status_code == 200, r.text
        link = r.json()["link"]
        assert link["trace_id"] == trace and link["status"] == "open"
        assert link["created_by"] == "admin-1" and link["url"] == GOOD["url"]
    assert client.post(f"{_PFX}/session/nope/links", json=GOOD).status_code == 404


def test_a_long_label_is_refused():
    client, db, _ = _client()
    r = client.post(f"{_PFX}/session/t1/links", json={**GOOD, "label": "x" * 5000})
    assert r.status_code == 422
    assert db.links == {}
    with pytest.raises(LinkError):
        validate_link({**GOOD, "label": "x" * 5000})


def test_a_bad_url_is_a_422_and_stores_nothing():
    client, db, _ = _client()
    r = client.post(f"{_PFX}/session/t1/links", json={**GOOD, "url": "javascript:alert(1)"})
    assert r.status_code == 422 and db.links == {}


def test_put_updates_label_url_and_status_only():
    client, db, _ = _client()
    link = client.post(f"{_PFX}/session/t1/links", json=GOOD).json()["link"]
    r = client.put(f"{_PFX}/links/{link['id']}",
                   json={"status": "claimed_fixed", "label": "Fix landed"})
    assert r.status_code == 200, r.text
    assert r.json()["link"]["status"] == "claimed_fixed"
    assert r.json()["link"]["label"] == "Fix landed"
    assert r.json()["link"]["url"] == GOOD["url"]
    assert db.links[link["id"]][5] == "claimed_fixed"
    assert client.put(f"{_PFX}/links/{link['id']}", json={"status": "merged"}).status_code == 422
    assert client.put(f"{_PFX}/links/{link['id']}", json={}).status_code == 422
    assert client.put(f"{_PFX}/links/{link['id']}", json={"kind": "ticket"}).status_code == 422
    assert client.put(f"{_PFX}/links/missing", json={"status": "closed"}).status_code == 404


def test_links_are_listed_newest_first():
    client, db, _ = _client()
    ids = []
    for n in range(3):
        link = client.post(f"{_PFX}/session/t1/links",
                           json={**GOOD, "label": f"link {n}"}).json()["link"]
        # The clock is the router's; force a visible ordering in the store.
        db.links[link["id"]][7] = db.tick + timedelta(minutes=n)
        ids.append(link["id"])
    client.post(f"{_PFX}/session/t2/links", json=GOOD)
    got = client.get(f"{_PFX}/session/t1/links").json()["links"]
    assert [g["id"] for g in got] == list(reversed(ids))
    assert client.get(f"{_PFX}/session/t2/links").json()["links"][0]["trace_id"] == "t2"


def test_a_trace_with_no_links_lists_empty_and_an_unknown_trace_is_404():
    client, _, _ = _client()
    assert client.get(f"{_PFX}/session/t1/links").json() == {"links": []}
    assert client.get(f"{_PFX}/session/nope/links").status_code == 404


def test_link_writes_are_audited():
    client, db, _ = _client()
    link = client.post(f"{_PFX}/session/t1/links", json=GOOD).json()["link"]
    client.put(f"{_PFX}/links/{link['id']}", json={"status": "closed"})
    actions = {row[1]: json.loads(row[3]) for row in db.audit_rows}
    assert actions["stepstitch.link_created"]["link_id"] == link["id"]
    assert actions["stepstitch.link_created"]["trace_id"] == "t1"
    assert actions["stepstitch.link_updated"]["fields"] == ["status"]
    # The audit trail carries ids and field names, never the URL or label text.
    assert GOOD["url"] not in json.dumps([r[3] for r in db.audit_rows])


def test_ci_token_links_only_traces_it_verified():
    ci = {"user_id": "agent:ci-bot", "agent_id": "a1", "scope": "verify"}
    db = LinkDB()
    db.verifications.append(("t1", "agent:ci-bot"))
    db.verifications.append(("t2", "agent:someone-else"))
    client, _, _ = _client(ci, db)
    ok = client.post(f"{_PFX}/session/t1/links", json=GOOD)
    assert ok.status_code == 200 and ok.json()["link"]["created_by"] == "agent:ci-bot"
    assert client.post(f"{_PFX}/session/t2/links", json=GOOD).status_code == 403
    assert client.put(f"{_PFX}/links/{ok.json()['link']['id']}",
                      json={"status": "claimed_fixed"}).status_code == 200
    # A link on a trace it never verified cannot be edited by it either.
    other = db.links.setdefault("L2", ["L2", "t2", "other", "x", "https://a.example.com",
                                       "open", "admin-1", db.tick, db.tick])
    assert other[1] == "t2"
    assert client.put(f"{_PFX}/links/L2", json={"status": "closed"}).status_code == 403
    assert db.links["L2"][5] == "open"


def test_a_non_verify_agent_cannot_write_even_if_the_scope_table_were_bypassed():
    reader = {"user_id": "agent:reader", "agent_id": "a2", "scope": "repros"}
    db = LinkDB()
    db.verifications.append(("t1", "agent:reader"))
    client, _, _ = _client(reader, db)
    assert client.post(f"{_PFX}/session/t1/links", json=GOOD).status_code == 403
    assert client.get(f"{_PFX}/session/t1/links").status_code == 200


def test_repros_agent_can_read_but_not_write():
    from stepstitch_service.host.agents import scope_allows
    get, post, put = (f"{_PFX}/session/t1/links", f"{_PFX}/session/t1/links", f"{_PFX}/links/x")
    for scope in ("repros", "drafts"):
        assert scope_allows(scope, "GET", get)
        assert not scope_allows(scope, "POST", post)
        assert not scope_allows(scope, "PUT", put)
    assert not scope_allows("summaries", "GET", get)
    assert not scope_allows("none", "GET", get)
    assert scope_allows("verify", "POST", post) and scope_allows("verify", "PUT", put)
    assert not scope_allows("verify", "GET", get)     # CI writes links; it does not browse them
    assert not scope_allows("repros", "DELETE", put)


def test_a_verify_agent_cannot_tell_an_unknown_trace_or_link_from_an_unverified_one():
    ci = {"user_id": "agent:ci-bot", "agent_id": "a1", "scope": "verify"}
    db = LinkDB()
    db.verifications.append(("t1", "agent:ci-bot"))
    client, _, holder = _client(ci, db)
    # Unknown trace and a real trace it never verified answer identically.
    assert client.post(f"{_PFX}/session/nope/links", json=GOOD).status_code == 403
    assert client.post(f"{_PFX}/session/t2/links", json=GOOD).status_code == 403
    assert client.put(f"{_PFX}/links/missing", json={"status": "closed"}).status_code == 403
    # Operators still learn that something is missing.
    holder["actor"] = {"user_id": "admin-1"}
    assert client.post(f"{_PFX}/session/nope/links", json=GOOD).status_code == 404
    assert client.put(f"{_PFX}/links/missing", json={"status": "closed"}).status_code == 404


def test_put_with_a_bad_url_is_422_and_leaves_the_stored_url_alone():
    client, db, _ = _client()
    link = client.post(f"{_PFX}/session/t1/links", json=GOOD).json()["link"]
    r = client.put(f"{_PFX}/links/{link['id']}", json={"url": "javascript:alert(1)"})
    assert r.status_code == 422
    assert db.links[link["id"]][4] == GOOD["url"]


def test_writes_on_a_store_without_the_links_table_are_503_not_500():
    class OldStore(LinkDB):
        async def execute(self, query, params=()):
            if "stepstitch_trace_links" in query:
                raise RuntimeError("no such table: stepstitch_trace_links")
            await super().execute(query, params)

        async def fetchone(self, query, params=()):
            if "stepstitch_trace_links" in query:
                raise RuntimeError("no such table: stepstitch_trace_links")
            return await super().fetchone(query, params)

    client, _, _ = _client(db=OldStore())
    post = client.post(f"{_PFX}/session/t1/links", json=GOOD)
    put = client.put(f"{_PFX}/links/x", json={"status": "closed"})
    for r in (post, put):
        assert r.status_code == 503
        assert "needs its database migrated" in r.json()["detail"]
