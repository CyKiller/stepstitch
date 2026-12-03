"""Local onboarding: pairing data, its production gate, and the connect pane's contract.

The console can hand a developer a ready-to-paste snippet only because local mode returns
the generated ingest credential to an admin. That is a deliberate, narrow exception, so
these tests pin both halves: it works locally, and it can never leak from a deployed host.
"""
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
from stepstitch_service.blockers import explain
from stepstitch_service.cli import run_init
from stepstitch_service.host.dashboard import DASHBOARD_HTML

from server.auth import build_auth
from server.host import build_app
from server.localdb import build_local_db_callables, connect_local

ADMIN = "admin-secret"
INGEST = "ingest-secret"
_PFX = "/api/stepstitch/v1"

_PAYLOAD = {
    "app_id": "my-app",
    "footsteps": [{"timestamp": "t", "type": "api_error", "route": "/transfer",
                   "label": "[masked]", "metadata": {"status": 500}}],
    "metadata": {"sdk_version": "0.8.0"},
}


def _client(tmp_path, *, local_mode):
    conn = connect_local(tmp_path / "local.db")
    get_user_id, require_admin = build_auth(ADMIN, INGEST)
    execute, fetchone, fetchall = build_local_db_callables(conn)
    app: FastAPI = build_app(
        get_user_id=get_user_id, require_admin=require_admin,
        execute=execute, fetchone=fetchone, fetchall=fetchall,
        admin_token=ADMIN, ingest_token=INGEST, local_mode=local_mode,
    )
    return TestClient(app), conn


def _bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_local_mode_hands_the_ingest_token_to_the_operator(tmp_path):
    client, conn = _client(tmp_path, local_mode=True)
    try:
        status = client.get("/admin/status", headers=_bearer(ADMIN)).json()
        assert status["local_mode"] is True
        assert status["local_ingest_token"] == INGEST
    finally:
        conn.close()


def test_a_deployed_host_never_returns_the_ingest_token(tmp_path):
    # The same endpoint, same admin, without local mode: the credential is simply absent.
    client, conn = _client(tmp_path, local_mode=False)
    try:
        status = client.get("/admin/status", headers=_bearer(ADMIN)).json()
        assert status["local_mode"] is False
        assert status["local_ingest_token"] is None
    finally:
        conn.close()


def test_the_pairing_data_is_admin_gated(tmp_path):
    client, conn = _client(tmp_path, local_mode=True)
    try:
        # The ingest token cannot read the status that would reveal it.
        assert client.get("/admin/status", headers=_bearer(INGEST)).status_code == 401
        assert client.get("/admin/status").status_code == 401
    finally:
        conn.close()


def test_the_connection_check_separates_a_real_app_from_the_demo_app(tmp_path):
    """The check's whole value is answering 'is MY app wired up?', so it must not be
    satisfied by the demo bank app's seeded report."""
    client, conn = _client(tmp_path, local_mode=True)
    try:
        client.post(f"{_PFX}/session",
                    json=dict(_PAYLOAD, app_id="demo-bank"), headers=_bearer(INGEST))
        listed = client.get(f"{_PFX}/sessions?limit=50", headers=_bearer(ADMIN)).json()
        real = [s for s in listed["sessions"] if s["app_id"] != "demo-bank"]
        assert real == []          # the demo alone -> still "not connected"

        client.post(f"{_PFX}/session", json=_PAYLOAD, headers=_bearer(INGEST))
        listed = client.get(f"{_PFX}/sessions?limit=50", headers=_bearer(ADMIN)).json()
        real = [s for s in listed["sessions"] if s["app_id"] != "demo-bank"]
        assert [s["app_id"] for s in real] == ["my-app"]
    finally:
        conn.close()


def test_the_connect_pane_ships_three_kits_and_keeps_the_token_server_side():
    html = DASHBOARD_HTML
    for label in ('"Next.js"', '"Express"', '"Browser only"'):
        assert label in html
    # The framework kits proxy through the developer's own server: the browser bundle
    # never carries the credential. Only the explicitly-labelled local-only kit inlines it.
    assert "process.env.STEPSTITCH_INGEST_TOKEN" in html
    assert "Local evaluation only" in html
    # The check exists and knows what does not count as a connection: the demo app's
    # report. The console's own sample report is retired (demo mode replaces it). Since
    # 0.15.0 it is step 1 of the Setup page, and the host decides what counts (GET
    # /admin/setup excludes the demo app; see the test below), so the page cannot disagree.
    assert "Check for a report" in html
    assert 'adminApi("/setup")' in html
    assert "console-sample" not in html


def test_an_empty_host_opens_on_two_choices_not_the_checklist():
    # Screen A: try the demo, or connect your own app. "Set up my app" opens the Setup
    # page (screen E), which replaced the old settings checklist and connect pane.
    html = DASHBOARD_HTML
    assert "StepStitch is running on this machine" in html
    assert "npx stepstitch start --demo" in html
    assert "Set up my app" in html
    assert "See every setting" not in html
    assert "Let's get this working" not in html


def test_setup_names_the_newest_captured_failure_and_skips_the_demo(tmp_path):
    """The Setup page tests the newest failure from the developer's own app, and titles
    itself with that app. The demo app's report never counts as a capture."""
    client, conn = _client(tmp_path, local_mode=True)
    try:
        client.post(f"{_PFX}/session",
                    json=dict(_PAYLOAD, app_id="demo-bank"), headers=_bearer(INGEST))
        state = client.get("/admin/setup", headers=_bearer(ADMIN)).json()
        assert state["newest"] is None
        assert state["steps"][0] == {"id": "capture", "done": False,
                                     "detail": "Nothing captured yet"}

        sent = client.post(f"{_PFX}/session", json=_PAYLOAD, headers=_bearer(INGEST)).json()
        state = client.get("/admin/setup", headers=_bearer(ADMIN)).json()
        assert state["newest"] == {"trace_id": sent["trace_id"], "app_id": "my-app"}
        assert state["steps"][0]["done"] is True
        assert state["steps"][0]["detail"].startswith("1 report received")
    finally:
        conn.close()


def test_init_sample_report_never_counts_as_a_capture(tmp_path):
    """`stepstitch init` proves the wiring with a synthetic report under the app's own id.
    It must not tick step 1 or become the failure the Setup page tests."""
    client, conn = _client(tmp_path, local_mode=True)
    app_dir = tmp_path / "app"
    app_dir.mkdir()

    def transport(url, method, headers, body):
        path = url.split("127.0.0.1:9", 1)[1].split("/", 1)[1]
        res = client.request(method, "/" + path, headers=headers, content=body)
        try:
            return res.status_code, res.json()
        except ValueError:
            return res.status_code, None

    try:
        code, _, summary = run_init(
            directory=app_dir, host="http://127.0.0.1:9", framework="express",
            env={"STEPSTITCH_INGEST_TOKEN": INGEST}, transport=transport)
        assert code == 0 and summary.get("trace_id")          # the sample really arrived
        state = client.get("/admin/setup", headers=_bearer(ADMIN)).json()
        assert state["newest"] is None
        assert state["steps"][0]["done"] is False
    finally:
        conn.close()


def test_failure_page_blocker_words_are_the_hosts_own(tmp_path):
    """/execution carries blockers.explain() per blocker, so the failure page says what the
    Setup page and the CLI say, including the template and the 'changing parts' wording."""
    client, conn = _client(tmp_path, local_mode=True)
    steps = [
        {"timestamp": "t", "type": "navigation", "route": "/accounts/:accountId",
         "label": "[masked]"},
        {"timestamp": "t", "type": "api_error", "route": "/accounts/:accountId",
         "label": "[masked]", "metadata": {"status": 500}},
    ]
    try:
        sent = client.post(f"{_PFX}/session", json=dict(_PAYLOAD, footsteps=steps),
                           headers=_bearer(INGEST)).json()
        body = client.get(f"/admin/session/{sent['trace_id']}/execution",
                          headers=_bearer(ADMIN)).json()
        item = next(b for b in body["blockers"] if b["id"] == "route_params")
        stored = json.loads(conn.execute(
            "SELECT footsteps FROM stepstitch_traces WHERE id = ?",
            (sent["trace_id"],)).fetchone()[0])
        assert item["explained"]["sentence"] == explain(item, stored)["sentence"]
        assert "(/accounts/:accountId)" in item["explained"]["sentence"]
        assert "changing parts" in item["explained"]["sentence"]
        assert item["explained"]["names"] == ["accountId"]
        assert item["explained"]["field"] == "route_params"
        # The Setup page's step 2 says the very same sentence.
        state = client.get("/admin/setup", headers=_bearer(ADMIN)).json()
        assert state["steps"][1]["detail"] == item["explained"]["sentence"]
    finally:
        conn.close()
