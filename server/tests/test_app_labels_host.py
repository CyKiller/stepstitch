"""App names — the admin config routes. In-memory fakes, no Postgres."""
import json

from fastapi.testclient import TestClient

from server.auth import build_auth
from server.host import build_app

ADMIN = "admin-secret"
INGEST = "ingest-secret"


class FakeDB:
    def __init__(self):
        self.config = {}
        self.audits = []
        self.app_ids = ["web", "mobile"]

    async def execute(self, query, params=()):
        s = " ".join(query.split()).upper()
        if s.startswith("DELETE FROM STEPSTITCH_CONFIG"):
            self.config.pop(params[0], None)
        elif s.startswith("INSERT INTO STEPSTITCH_CONFIG"):
            self.config[params[0]] = params[1]

    async def fetchone(self, query, params=()):
        s = " ".join(query.split())
        if "FROM stepstitch_config" in s:
            v = self.config.get(params[0])
            return (v,) if v is not None else None
        return (0,) if "count(*)" in s else None

    async def fetchall(self, query, params=()):
        s = " ".join(query.split())
        if s.startswith("SELECT DISTINCT app_id FROM stepstitch_traces"):
            return [(a,) for a in sorted(self.app_ids)]
        return []


def _client():
    db = FakeDB()
    get_user_id, require_admin = build_auth(ADMIN, INGEST)

    async def audit(action, actor, detail):
        db.audits.append((action, actor, detail))

    app = build_app(
        get_user_id=get_user_id, require_admin=require_admin,
        execute=db.execute, fetchone=db.fetchone, fetchall=db.fetchall,
        admin_token=ADMIN, ingest_token=INGEST, audit=audit,
    )
    return TestClient(app), db


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


DOC = {"apps": {"web": {"name": "Web checkout", "owner": "Payments"}}}


def test_app_config_routes_are_admin_only_and_audited():
    client, db = _client()
    assert client.get("/admin/config/apps").status_code in (401, 403)
    assert client.put("/admin/config/apps", json=DOC).status_code in (401, 403)
    assert client.get("/admin/config/apps", headers=_h(INGEST)).status_code in (401, 403)
    assert db.config == {} and db.audits == []

    put = client.put("/admin/config/apps", headers=_h(ADMIN), json=DOC)
    assert put.status_code == 200, put.text
    assert json.loads(db.config["app_labels"]) == DOC
    assert [a[0] for a in db.audits] == ["stepstitch.app_labels_update"]
    # The audit records the shape of the change, not the names.
    assert db.audits[0][2] == {"apps": 1}

    got = client.get("/admin/config/apps", headers=_h(ADMIN)).json()
    assert got["apps"] == DOC["apps"]
    assert got["seen"] == ["mobile", "web"]


def test_empty_host_and_invalid_input():
    client, db = _client()
    got = client.get("/admin/config/apps", headers=_h(ADMIN)).json()
    assert got["apps"] == {} and got["seen"] == ["mobile", "web"]
    bad = client.put("/admin/config/apps", headers=_h(ADMIN),
                     json={"apps": {"web": {"name": "x" * 81}}})
    assert bad.status_code == 400
    assert "app_labels" not in db.config
    assert client.put("/admin/config/apps", headers=_h(ADMIN),
                      json={"apps": {"web": {"name": 5}}}).status_code == 400


def test_the_read_only_demo_names_its_two_recorded_apps():
    from server.demo import build_demo_app

    demo = TestClient(build_demo_app())
    shapes = demo.get("/api/stepstitch/v1/shapes").json()["shapes"]
    assert shapes
    names = {}
    for shape in shapes:
        assert shape["apps"]
        assert all(a["count"] >= 1 for a in shape["apps"])
        names.update({a["id"]: a["name"] for a in shape["apps"]})
    assert names == {
        "demo-bank-web": "Online banking",
        "demo-bank-mobile-web": "Mobile web banking",
    }
    first = shapes[0]["apps"][0]["id"]
    kept = demo.get("/api/stepstitch/v1/shapes", params={"app": first}).json()["shapes"]
    assert kept and all(any(a["id"] == first for a in s["apps"]) for s in kept)
