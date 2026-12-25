"""GET /shapes — the console's board, end to end through the real router.

test_shapes.py covers the clustering logic directly. This covers the wiring: that ingest stores
a fingerprint, that traces sharing one collapse into a single shape, that verifications move it
between columns, and that the reads are audited. Its DB fake tracks the real column order (the
one in test_verification_endpoints.py predates the fingerprint columns).
"""
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient

from stepstitch_service import create_stepstitch_router, generate_playwright_test
from stepstitch_service.shapes import (
    STAGE_FIXED,
    STAGE_KNOWN,
    STAGE_ORDER,
    STAGE_REPRODUCED,
    STAGE_UNTRIAGED,
)
from stepstitch_service.verification.verdict import REFEREE_MIN_TEMPLATE_VERSION

_PFX = "/api/stepstitch/v1"


def _refereed(client, tid):
    """The CI referee fields a template-v2 workflow sends (verification/verdict.py):
    the pinned spec's hash, no changed test paths, the template version. Without them a
    red->green is recorded as unverified_template, never confirmed_fixed."""
    sha = client.get(f"{_PFX}/session/{tid}/playwright").headers["X-StepStitch-Script-SHA256"]
    return {"script_sha256": sha, "changed_test_paths": [],
            "template_version": REFEREE_MIN_TEMPLATE_VERSION}


class _DB:
    def __init__(self):
        self.traces = {}          # id -> dict
        self.order = []           # insertion order, newest last
        self.verifications = []
        self.audits = []
        # (trace_id, red_verdict, red_runs, red_failures[, held_out_red_verdict])
        self.frozen = []
        self.held_out_failed = []  # trace ids whose hidden check failed
        self.config = {}          # stepstitch_config rows: key -> JSON text
        self.frozen_at = {}       # trace id -> frozen_at
        # (trace_id, kind, label, url, status, updated_at)
        self.links = []
        self.in_queries = []      # every page-level annotation read, for assertions

    async def execute(self, query, params=()):
        q = " ".join(query.split())
        if q.startswith("INSERT INTO stepstitch_traces"):
            self.traces[params[0]] = {
                "id": params[0], "app_id": params[1], "project_id": params[2],
                "footsteps": params[5],
                "trace_metadata": params[6], "created_at": params[9], "fingerprint": params[10],
            }
            self.order.append(params[0])
        elif q.startswith("INSERT INTO stepstitch_verifications"):
            self.verifications.append({
                "trace_id": params[1], "pre_passed": params[2], "post_passed": params[3],
                "verdict": params[4], "fix_ref": params[5], "run_url": params[6],
                "fingerprint": params[7], "created_at": params[-1],
            })

    async def fetchone(self, query, params=()):
        q = " ".join(query.split())
        if "FROM stepstitch_config" in q:
            v = self.config.get(params[0])
            return (v,) if v is not None else None
        row = self.traces.get(params[0]) if params else None
        if q.startswith("SELECT footsteps, project_id"):
            return (row["footsteps"], row["project_id"]) if row else None
        if q.startswith("SELECT footsteps FROM stepstitch_traces"):
            return (row["footsteps"],) if row else None
        return None

    async def fetchall(self, query, params=()):
        q = " ".join(query.split())
        if q.startswith("SELECT id, fingerprint, created_at, app_id FROM stepstitch_traces"):
            rows = [self.traces[i] for i in reversed(self.order)][:params[-1]]
            return [(r["id"], r["fingerprint"], r["created_at"], r.get("app_id"))
                    for r in rows]
        if q.startswith("SELECT trace_id, verdict FROM stepstitch_verifications"):
            return [(v["trace_id"], v["verdict"]) for v in reversed(self.verifications)]
        if q.startswith("SELECT trace_id, fix_ref, run_url, fingerprint"):
            return [(v["trace_id"], v["fix_ref"], v["run_url"], v["fingerprint"])
                    for v in reversed(self.verifications) if v["verdict"] == params[0]]
        if q.startswith("SELECT trace_id, red_verdict, red_runs, red_failures, "
                        "held_out_red_verdict FROM stepstitch_frozen_repros"):
            return [tuple(r) + (None,) * (5 - len(r)) for r in self.frozen]
        if q.startswith("SELECT trace_id FROM stepstitch_verifications WHERE held_out_result"):
            return [(t,) for t in self.held_out_failed]
        # Whole-store aggregates for the leadership block (independent of the shape page).
        if q.startswith("SELECT fingerprint, app_id, MIN(created_at), MAX(created_at), "
                        "COUNT(*) FROM stepstitch_traces"):
            groups = {}
            for t in self.traces.values():
                if t["fingerprint"] is not None:
                    groups.setdefault((t["fingerprint"], t["app_id"]), []).append(t["created_at"])
            return [(fp, app, min(c), max(c), len(c)) for (fp, app), c in groups.items()]
        if q.startswith("SELECT fingerprint, MIN(created_at) FROM stepstitch_verifications "
                        "WHERE verdict = ? AND fingerprint IS NOT NULL GROUP BY fingerprint"):
            groups = {}
            for v in self.verifications:
                if v["verdict"] == params[0] and v["fingerprint"] is not None:
                    groups.setdefault(v["fingerprint"], []).append(v["created_at"])
            return [(fp, min(c)) for fp, c in groups.items()]
        if q.startswith("SELECT t.fingerprint, MIN(v.created_at) FROM stepstitch_verifications "
                        "v JOIN stepstitch_traces t ON t.id = v.trace_id WHERE v.verdict = ? "
                        "AND t.fingerprint IS NOT NULL"):
            groups = {}       # every confirmed row, through its trace (proof.first_proofs)
            for v in self.verifications:
                t = self.traces.get(v["trace_id"])
                if t and t["fingerprint"] is not None and v["verdict"] == params[0]:
                    groups.setdefault(t["fingerprint"], []).append(v["created_at"])
            return [(fp, min(c)) for fp, c in groups.items()]
        if q.startswith("SELECT DISTINCT t.fingerprint FROM stepstitch_trace_links l JOIN "
                        "stepstitch_traces t ON t.id = l.trace_id WHERE l.status = ? AND "
                        "t.fingerprint IS NOT NULL"):
            return [(fp,) for fp in {self.traces[r[0]]["fingerprint"] for r in self.links
                                     if r[4] == params[0] and r[0] in self.traces
                                     and self.traces[r[0]]["fingerprint"] is not None}]
        if q.startswith("SELECT MIN(created_at) FROM stepstitch_traces"):
            times = [t["created_at"] for t in self.traces.values()]
            return [(min(times) if times else None,)]
        # Page-level annotations: always by the loaded trace ids, in chunks.
        self.in_queries.append(q)
        if q.startswith("SELECT trace_id, MIN(created_at) FROM stepstitch_verifications "
                        "WHERE verdict = ? AND trace_id IN"):
            found = {}
            for v in self.verifications:
                if v["verdict"] == params[0] and v["trace_id"] in params[1:]:
                    found.setdefault(v["trace_id"], []).append(v["created_at"])
            return [(t, min(c)) for t, c in found.items()]
        if q.startswith("SELECT trace_id, MAX(created_at) FROM stepstitch_verifications "
                        "WHERE verdict IN"):
            found = {}
            for v in self.verifications:
                if v["verdict"] in params[:3] and v["trace_id"] in params[3:]:
                    found.setdefault(v["trace_id"], []).append(v["created_at"])
            return [(t, max(c)) for t, c in found.items()]
        if q.startswith("SELECT trace_id, MAX(frozen_at) FROM stepstitch_frozen_repros "
                        "WHERE trace_id IN"):
            return [(t, w) for t, w in self.frozen_at.items() if t in params]
        if q.startswith("SELECT trace_id, kind, label, url, status, updated_at FROM "
                        "stepstitch_trace_links WHERE trace_id IN"):
            return [r for r in self.links if r[0] in params]
        self.in_queries.pop()
        if q.startswith("SELECT trace_id, created_at FROM stepstitch_verifications"):
            return [(v["trace_id"], v["created_at"]) for v in reversed(self.verifications)
                    if v["verdict"] == params[0]]
        if q.startswith("SELECT id, footsteps FROM stepstitch_traces WHERE id IN"):
            return [(i, self.traces[i]["footsteps"]) for i in params if i in self.traces]
        return []


def _build(clock=None):
    db = _DB()

    async def audit(action, actor, detail):
        db.audits.append((action, detail))

    router = create_stepstitch_router(
        get_user_id=lambda: "u", require_admin=lambda: {"user_id": "admin"},
        execute=db.execute, fetchone=db.fetchone, fetchall=db.fetchall,
        audit=audit, generate_playwright_test=generate_playwright_test, clock=clock,
    )
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app), db


def _ingest(client, route="/accounts/:id/transfer", status=500,
            selector="[data-testid=review-transfer]", app_id="a"):
    return client.post(f"{_PFX}/session", json={
        "app_id": app_id,
        "footsteps": [
            {"timestamp": "t0", "type": "click", "route": route, "target": selector,
             "label": "[masked]"},
            {"timestamp": "t1", "type": "api_error", "route": route, "label": "[masked]",
             "metadata": {"status": status, "method": "POST",
                          "endpoint": "/api" + route.rstrip("/") + "s"}},
        ],
        "metadata": {"sdk_version": "0.6.0"},
    }).json()["trace_id"]


def test_ingest_stores_a_fingerprint():
    client, db = _build()
    tid = _ingest(client)
    assert db.traces[tid]["fingerprint"], "ingest must persist the structural fingerprint"
    assert "/accounts/:id/transfer" in db.traces[tid]["fingerprint"]


def test_three_reports_of_one_bug_are_one_shape():
    client, _ = _build()
    for _ in range(3):
        _ingest(client)
    body = client.get(f"{_PFX}/shapes").json()
    assert len(body["shapes"]) == 1
    assert body["shapes"][0]["occurrences"] == 3


def test_different_failures_stay_separate():
    client, _ = _build()
    _ingest(client)
    _ingest(client, route="/checkout", status=422, selector="[data-testid=apply-promo]")
    body = client.get(f"{_PFX}/shapes").json()
    assert len(body["shapes"]) == 2


def test_board_carries_every_stage_and_places_shapes():
    client, _ = _build()
    _ingest(client)
    body = client.get(f"{_PFX}/shapes").json()
    assert body["stages"] == list(STAGE_ORDER)
    assert list(body["board"]) == list(STAGE_ORDER)
    assert len(body["board"][STAGE_UNTRIAGED]) == 1


def test_a_verification_moves_the_shape_between_columns():
    client, _ = _build()
    tid = _ingest(client)
    client.post(f"{_PFX}/session/{tid}/verify", json={"pre_passed": False})
    assert client.get(f"{_PFX}/shapes").json()["shapes"][0]["stage"] == STAGE_REPRODUCED

    client.post(f"{_PFX}/session/{tid}/verify",
                json={"pre_passed": False, "post_passed": True, "fix_ref": "PR-42",
                      **_refereed(client, tid)})
    assert client.get(f"{_PFX}/shapes").json()["shapes"][0]["stage"] == STAGE_FIXED


def test_a_new_report_of_an_already_fixed_shape_lands_in_known():
    client, _ = _build()
    old = _ingest(client)
    client.post(f"{_PFX}/session/{old}/verify",
                json={"pre_passed": False, "post_passed": True, "fix_ref": "PR-42",
                      **_refereed(client, old)})
    # The regression comes back as a fresh trace with the same structure.
    new = _ingest(client)
    shapes = client.get(f"{_PFX}/shapes").json()["shapes"]
    # Same structure, so it joins the existing shape rather than starting a new one.
    assert len(shapes) == 1
    assert new in shapes[0]["trace_ids"]
    assert shapes[0]["stage"] == STAGE_FIXED  # its own confirmed fix outranks resemblance


def test_prior_fix_from_a_different_shape_promotes_to_known():
    client, _ = _build()
    old = _ingest(client, route="/accounts/:id/transfer")
    client.post(f"{_PFX}/session/{old}/verify",
                json={"pre_passed": False, "post_passed": True, "fix_ref": "PR-42",
                      **_refereed(client, old)})
    # Same route + diagnostic shape, different terminal selector -> similar, not identical.
    _ingest(client, route="/accounts/:id/transfer", selector="[data-testid=confirm-transfer]")
    shapes = client.get(f"{_PFX}/shapes").json()["shapes"]
    known = [s for s in shapes if s["stage"] == STAGE_KNOWN]
    assert len(known) == 1
    assert known[0]["prior_fixes"][0]["fix_ref"] == "PR-42"


def test_shape_detail_round_trips_and_404s():
    client, _ = _build()
    _ingest(client)
    sid = client.get(f"{_PFX}/shapes").json()["shapes"][0]["shape_id"]
    detail = client.get(f"{_PFX}/shapes/{sid}")
    assert detail.status_code == 200
    assert detail.json()["shape"]["shape_id"] == sid
    assert client.get(f"{_PFX}/shapes/shp_nope").status_code == 404


def test_shape_reads_are_audited():
    client, db = _build()
    _ingest(client)
    client.get(f"{_PFX}/shapes")
    assert any(a[0] == "stepstitch.shapes" for a in db.audits)
    sid = client.get(f"{_PFX}/shapes").json()["shapes"][0]["shape_id"]
    client.get(f"{_PFX}/shapes/{sid}")
    assert any(a[0] == "stepstitch.shape" for a in db.audits)


def test_shapes_expose_no_trace_body():
    # The board is structural only — no explanation, no footsteps, no metadata.
    client, _ = _build()
    _ingest(client)
    raw = client.get(f"{_PFX}/shapes").text
    for leaked in ("explanation", "footsteps", "trace_metadata", "_scrub"):
        assert leaked not in raw


# ---- overview ---------------------------------------------------------------------------
# The console renders these numbers rather than recomputing them. Before this, metrics.py was
# fully tested and imported by nothing, while the console mirrored the same maths in
# JavaScript — so the arithmetic actually on screen was the one copy under no test at all.

def test_shapes_serves_the_overview_block():
    client, _ = _build()
    for _ in range(3):
        _ingest(client)
    _ingest(client, route="/checkout", status=422, selector="[data-testid=apply-promo]")

    ov = client.get(f"{_PFX}/shapes").json()["overview"]
    assert ov["total"] == 2                 # two distinct shapes
    assert ov["open"] == 2
    assert ov["people_affected"] == 4       # 3 transfer reports + 1 checkout
    assert ov["pages"][0] == {"route": "/accounts/:id/transfer", "people": 3}


def test_overview_axis_is_thirty_days_ending_today():
    client, _ = _build()
    _ingest(client)
    ov = client.get(f"{_PFX}/shapes").json()["overview"]
    assert len(ov["days"]) == 30
    assert ov["days"] == sorted(ov["days"]), "axis must run oldest-first"
    assert ov["days"][-1] == datetime.now(timezone.utc).date().isoformat()
    # Both series are keyed to that axis, so they line up on the same x-positions.
    assert len(ov["series"]) == len(ov["new_shapes_series"]) == 30


def test_overview_charts_people_not_shape_count():
    """Four reports of one bug is one shape but four people — the chart must show four.

    This is the whole point of the series change: plotting new-shapes-per-day drew a flat
    line on real data because a deployment yields a handful of distinct failures a month.
    """
    client, _ = _build()
    for _ in range(4):
        _ingest(client)
    ov = client.get(f"{_PFX}/shapes").json()["overview"]
    assert sum(ov["series"]) == 4            # people
    assert sum(ov["new_shapes_series"]) == 1  # distinct failures


# ---- needs_you / headline: additive keys on the overview ---------------------------------

def _groups(client):
    ov = client.get(f"{_PFX}/shapes").json()["overview"]
    return {g["group"]: g["items"] for g in ov["needs_you"]}, ov["headline"]


def test_overview_gains_needs_you_and_headline_without_changing_existing_keys():
    client, _ = _build()
    for _ in range(3):
        _ingest(client)
    body = client.get(f"{_PFX}/shapes").json()
    ov = body["overview"]
    for key in ("open", "people_affected", "fixed", "repeat_rate", "days", "series",
                "new_shapes_series", "stages", "pages", "total"):
        assert key in ov
    assert ov["open"] == 1 and ov["people_affected"] == 3
    assert {k: ov["headline"][k] for k in ("need_you", "proven_7d", "people_open")} == {
        "need_you": 1, "proven_7d": 0, "people_open": 3}
    [group] = ov["needs_you"]
    assert group["group"] == "waiting_first_run"
    assert group["items"][0]["people"] == 3 and group["items"][0]["action"] == "run_test"
    # The shape itself only gained keys.
    assert body["shapes"][0]["frozen"] is False and body["shapes"][0]["red_runs"] is None


def test_needs_you_follows_the_freeze_rows_and_verdicts():
    client, db = _build()
    ready = _ingest(client)
    bad = _ingest(client, route="/checkout", status=422, selector="[data-testid=apply-promo]")
    nullish = _ingest(client, route="/login", status=401, selector="[data-testid=sign-in]")
    db.frozen = [(ready, "reproduced", 5, 5), (bad, "reproduced", 5, 5),
                 (nullish, "reproduced", None, None)]
    client.post(f"{_PFX}/session/{bad}/verify", json={
        "pre_passed": False, "post_passed": True,
        **{**_refereed(client, bad), "changed_test_paths": ["tests/a.spec.ts"]}})
    groups, head = _groups(client)
    assert [i["action"] for i in groups["ready_for_fix"]] == ["copy_for_agent"]
    assert [i["action"] for i in groups["proof_failed"]] == ["review_fix"]
    # NULL referee columns (a host that never writes them) is never "ready for a fix".
    assert len(groups["waiting_first_run"]) == 1 and "ready_for_fix" in groups
    assert head["need_you"] == 3


def test_headline_proven_uses_the_routers_clock():
    now = [datetime.now(timezone.utc) + timedelta(hours=1)]   # just after the proof is recorded
    client, _ = _build(clock=lambda: now[0])
    tid = _ingest(client)
    client.post(f"{_PFX}/session/{tid}/verify",
                json={"pre_passed": False, "post_passed": True, **_refereed(client, tid)})
    _, head = _groups(client)
    assert head["proven_7d"] == 1 and head["need_you"] == 0
    now[0] = now[0] + timedelta(days=30)                # a month later it is not recent
    _, head = _groups(client)
    assert head["proven_7d"] == 0


def test_needs_you_items_carry_the_why_facts():
    # Each row's one-line reason comes with the item, so the console never reads every row's
    # execution (an audited admin read each) just to say why a failure is there.
    client, db = _build()
    ready = _ingest(client)
    tried = _ingest(client, route="/checkout", status=422, selector="[data-testid=apply-promo]")
    blocked = client.post(f"{_PFX}/session", json={
        "app_id": "a",
        "footsteps": [
            {"timestamp": "t0", "type": "navigation", "route": "/orders/:id", "label": "[masked]"},
            {"timestamp": "t1", "type": "api_error", "route": "/orders/:id", "label": "[masked]",
             "metadata": {"status": 500, "method": "GET", "endpoint": "/api/orders/:id"}},
        ],
        "metadata": {"sdk_version": "0.6.0"},
    }).json()["trace_id"]
    db.frozen = [(ready, "reproduced", 5, 5, "reproduced")]
    client.post(f"{_PFX}/session/{tried}/verify", json={
        "pre_passed": False, "post_passed": False, **_refereed(client, tried)})
    groups, head = _groups(client)

    [item] = groups["ready_for_fix"]
    assert (item["red_runs"], item["red_failures"], item["held_out_check"]) == (5, 5, "armed")
    assert item["proof"] is None and item["blocker"] is None

    # A fix that was tried while the test still failed is the plainest failed fix: it is in
    # "Fix failed its proof" (review_fix), not waiting for a first run.
    [item] = groups["proof_failed"]
    assert item["action"] == "review_fix" and item["proof"] == "not_fixed"

    [item] = groups["needs_setting"]
    assert item["action"] == "add_setting" and item["route"] == "/orders/:id"
    assert item["blocker"]["field"] == "route_params" and item["blocker"]["names"] == ["id"]
    assert item["blocker"]["sentence"].startswith("This page has an id in its address")
    assert head["need_you"] == 3
    assert blocked


def _build_reading(wrap):
    """_build, with the router's fetchall replaced by ``wrap(db.fetchall)``."""
    db = _DB()

    async def audit(action, actor, detail):
        db.audits.append((action, detail))

    router = create_stepstitch_router(
        get_user_id=lambda: "u", require_admin=lambda: {"user_id": "admin"},
        execute=db.execute, fetchone=db.fetchone, fetchall=wrap(db.fetchall),
        audit=audit, generate_playwright_test=generate_playwright_test,
    )
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app), db


def test_needs_you_reads_surface_a_real_database_error():
    """Only a store that predates a column or table falls back to defaults. Any other
    error is real: it must not read as "nothing frozen" or "no failed hidden check"."""
    import pytest

    for marker in ("FROM stepstitch_frozen_repros", "WHERE held_out_result",
                   "WHERE verdict = ? ORDER BY created_at"):
        def wrap(real, marker=marker):
            async def broken(query, params=()):
                if marker in " ".join(query.split()):
                    raise RuntimeError("database disk image is malformed")
                return await real(query, params)
            return broken

        client, _ = _build_reading(wrap)
        _ingest(client)
        with pytest.raises(RuntimeError, match="malformed"):
            client.get(f"{_PFX}/shapes")


def test_needs_you_reads_tolerate_an_older_store():
    tid = []

    def wrap(real):
        async def older(query, params=()):
            q = " ".join(query.split())
            if "held_out_red_verdict" in q:
                raise RuntimeError("no such column: held_out_red_verdict")
            if "WHERE held_out_result" in q:
                raise RuntimeError("no such column: held_out_result")
            if q.startswith("SELECT trace_id, red_verdict, red_runs, red_failures FROM"):
                return [(tid[0], "reproduced", 5, 5)]
            return await real(query, params)
        return older

    client, _ = _build_reading(wrap)
    tid.append(_ingest(client))
    groups, _ = _groups(client)
    [item] = groups["ready_for_fix"]
    assert (item["red_runs"], item["red_failures"]) == (5, 5)
    assert item["held_out_check"] is None


def test_needs_you_reads_are_newest_first():
    seen = []

    def wrap(real):
        async def spy(query, params=()):
            seen.append(" ".join(query.split()))
            return await real(query, params)
        return spy

    client, _ = _build_reading(wrap)
    _ingest(client)
    client.get(f"{_PFX}/shapes")
    frozen = [q for q in seen if "FROM stepstitch_frozen_repros" in q
              and "MAX(frozen_at)" not in q]
    assert frozen and all("ORDER BY frozen_at DESC LIMIT" in q for q in frozen)
    # The freeze-time read is by trace id and aggregated: no cap that could drop a row.
    times = [q for q in seen if "MAX(frozen_at)" in q]
    assert times and all("LIMIT" not in q and "GROUP BY trace_id" in q for q in times)
    failed = [q for q in seen if "WHERE held_out_result" in q]
    assert failed and all("LIMIT" not in q for q in failed)


# --- app names and the app filter ------------------------------------------------------------

def _two_apps():
    client, db = _build()
    _ingest(client, app_id="web")
    _ingest(client, app_id="web")
    _ingest(client, app_id="mobile")
    _ingest(client, route="/checkout", status=422, selector="[data-testid=apply-promo]",
            app_id="mobile")
    return client, db


def test_shapes_carry_their_apps_with_counts():
    import json
    client, db = _two_apps()
    db.config["app_labels"] = json.dumps(
        {"apps": {"web": {"name": "Web checkout", "owner": "Payments"}}})
    shapes = client.get(f"{_PFX}/shapes").json()["shapes"]
    by_count = {s["occurrences"]: s for s in shapes}
    assert by_count[3]["apps"] == [
        {"id": "web", "name": "Web checkout", "count": 2},
        {"id": "mobile", "name": "mobile", "count": 1},
    ]
    assert by_count[1]["apps"] == [{"id": "mobile", "name": "mobile", "count": 1}]
    one = client.get(f"{_PFX}/shapes/{by_count[3]['shape_id']}").json()["shape"]
    assert one["apps"] == by_count[3]["apps"]


def test_app_filter_keeps_shapes_with_a_trace_in_that_app():
    client, _ = _two_apps()
    assert len(client.get(f"{_PFX}/shapes").json()["shapes"]) == 2
    web = client.get(f"{_PFX}/shapes", params={"app": "web"}).json()
    assert [s["occurrences"] for s in web["shapes"]] == [3]
    assert sum(len(c) for c in web["board"].values()) == 1
    mobile = client.get(f"{_PFX}/shapes", params={"app": "mobile"}).json()
    assert len(mobile["shapes"]) == 2
    assert client.get(f"{_PFX}/shapes", params={"app": "nope"}).json()["shapes"] == []


def test_a_report_arriving_while_shapes_are_read_does_not_cost_a_shape_its_apps():
    """apps come from the same read the shapes are built from. A second read of the newest
    traces could see a later window (a report ingested in between), leaving the oldest
    trace of the page without an app, and dropping its shape under ?app=."""
    state = {"db": None, "added": False}

    def wrap(fetchall):
        async def reading(query, params=()):
            rows = await fetchall(query, params)
            q = " ".join(query.split())
            if q.startswith("SELECT id, fingerprint, created_at") and not state["added"]:
                state["added"] = True            # a report lands right after this read
                db = state["db"]
                db.traces["late"] = dict(db.traces[db.order[-1]], id="late",
                                         app_id="other",
                                         created_at=datetime(2099, 1, 1, tzinfo=timezone.utc))
                db.order.append("late")
            return rows
        return reading

    client, db = _build_reading(wrap)
    state["db"] = db
    _ingest(client, app_id="web")
    _ingest(client, route="/checkout", status=422, selector="[data-testid=apply-promo]",
            app_id="mobile")
    shapes = client.get(f"{_PFX}/shapes", params={"limit": 2}).json()["shapes"]
    assert sorted(a["id"] for s in shapes for a in s["apps"]) == ["mobile", "web"]


def test_a_host_with_no_labels_still_lists_shapes():
    client, _ = _two_apps()
    body = client.get(f"{_PFX}/shapes").json()
    assert body["status"] == "ok" and len(body["shapes"]) == 2
    assert all(a["name"] == a["id"] for s in body["shapes"] for a in s["apps"])


def test_corrupt_labels_and_a_store_without_the_app_read_do_not_break_shapes():
    client, db = _two_apps()
    db.config["app_labels"] = "{not json"
    assert len(client.get(f"{_PFX}/shapes").json()["shapes"]) == 2


# --- role-page metrics: time to a proven fix, claimed versus proven, counts by app -----------

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
OLD = "2026-10-01T00:00:00+00:00"        # a store that has been collecting since October


def _at(db, tid, iso):
    db.traces[tid]["created_at"] = iso


def _prove(client, db, tid, iso):
    client.post(f"{_PFX}/session/{tid}/verify", json={
        "pre_passed": False, "post_passed": True, **_refereed(client, tid)})
    db.verifications[-1]["created_at"] = iso


def _overview(client, **params):
    return client.get(f"{_PFX}/shapes", params=params).json()["overview"]


def _routes(n):
    return [dict(route=f"/r{i}", status=500 + i, selector=f"[data-testid=b{i}]")
            for i in range(n)]


def test_overview_gains_leadership_and_headline_numbers_additively():
    client, db = _build(clock=lambda: NOW)
    tid = _ingest(client, app_id="web")
    _at(db, tid, "2026-11-28T00:00:00+00:00")
    db.traces[_ingest(client, route="/old")]["created_at"] = OLD
    _prove(client, db, tid, "2026-11-28T06:00:00+00:00")
    ov = _overview(client)
    assert ov["headline"]["median_report_to_proven_hours"] == 6.0
    assert ov["headline"]["proven_first_7d"] == 1 and ov["headline"]["claimed_unproven"] == 0
    lead = ov["leadership"]
    assert len(lead["weeks"]) == 8 and lead["weeks"][-1] == {"start": "2026-11-30", "proven": 0}
    assert lead["weeks"][-2] == {"start": "2026-11-23", "proven": 1}
    assert lead["covered_since"] == OLD and lead["app"] is None
    assert lead["median_report_to_proven_hours"] == 6.0
    assert lead["previous_median_report_to_proven_hours"] is None
    assert lead["reports_fixed"] == 1 and lead["came_back"] == 0
    assert {a["id"]: (a["open"], a["proven"]) for a in lead["by_app"]} == {
        "web": (0, 1), "a": (1, 0)}


def test_leadership_comes_from_the_whole_store_not_the_page_of_newest_traces():
    client, db = _build(clock=lambda: NOW)
    tids = [_ingest(client, **kw) for kw in _routes(6)]
    for i, tid in enumerate(tids):
        _at(db, tid, f"2026-11-1{i}T00:00:00+00:00")
        _prove(client, db, tid, f"2026-11-1{i}T04:00:00+00:00")
    db.traces[_ingest(client, route="/oldest")]["created_at"] = OLD
    body = client.get(f"{_PFX}/shapes", params={"limit": 2, "weeks": 4}).json()
    assert len(body["shapes"]) == 2                         # the page is two traces long
    lead = body["overview"]["leadership"]
    assert lead["reports_fixed"] == 6                        # the window is not
    assert sum(w["proven"] for w in lead["weeks"]) == 6
    assert lead["median_report_to_proven_hours"] == 4.0


def test_a_store_that_starts_mid_window_measures_from_where_its_data_starts():
    client, db = _build(clock=lambda: NOW)
    tid = _ingest(client)
    _at(db, tid, "2026-11-20T00:00:00+00:00")
    _prove(client, db, tid, "2026-11-28T00:00:00+00:00")
    lead = _overview(client, weeks=4)["leadership"]
    assert lead["covered_since"] == "2026-11-20T00:00:00+00:00"
    assert lead["window_start"] == "2026-11-20T00:00:00+00:00"
    assert [w["proven"] for w in lead["weeks"]] == [None, 0, 1, 0]
    assert lead["median_report_to_proven_hours"] == 192.0
    assert lead["previous_median_report_to_proven_hours"] is None
    assert lead["reports_fixed"] == 1 and lead["came_back"] == 0


def test_leadership_for_one_app_counts_only_that_apps_reports():
    client, db = _build(clock=lambda: NOW)
    web = _ingest(client, app_id="web")
    mobile = _ingest(client, app_id="mobile")           # the same failure, another app
    base = _ingest(client, route="/old", app_id="web")
    _at(db, base, OLD)
    _at(db, web, "2026-11-28T00:00:00+00:00")
    _at(db, mobile, "2026-11-27T00:00:00+00:00")
    _prove(client, db, mobile, "2026-11-27T05:00:00+00:00")
    everyone = _overview(client)["leadership"]
    assert everyone["app"] is None and everyone["reports_fixed"] == 2
    only_web = _overview(client, app="web")["leadership"]
    assert only_web["app"] == "web" and only_web["reports_fixed"] is not None
    # The failure is proven (on the mobile trace), so web's one report counts as fixed; the
    # proof precedes web's first report, so there is no web duration to put in the median.
    assert only_web["reports_fixed"] == 1 and only_web["median_report_to_proven_hours"] is None
    assert [a["id"] for a in only_web["by_app"]] == ["web"]
    only_mobile = _overview(client, app="mobile")["leadership"]
    assert only_mobile["reports_fixed"] == 1
    assert only_mobile["median_report_to_proven_hours"] == 5.0


def test_weeks_query_selects_the_window_and_is_bounded():
    client, _ = _build()
    assert len(_overview(client, weeks=3)["leadership"]["weeks"]) == 3
    assert client.get(f"{_PFX}/shapes", params={"weeks": 0}).status_code == 422
    assert client.get(f"{_PFX}/shapes", params={"weeks": 27}).status_code == 422


def test_an_empty_store_gives_nulls_and_empties_not_zeros():
    ov = _overview(_build()[0])
    lead = ov["leadership"]
    assert ov["headline"]["median_report_to_proven_hours"] is None
    assert ov["headline"]["proven_first_7d"] is None
    assert lead["covered_since"] is None and lead["by_app"] == []
    assert lead["reports_fixed"] is None and lead["median_report_to_proven_hours"] is None
    assert all(w["proven"] is None for w in lead["weeks"])


def test_claimed_link_counts_until_proven_and_newest_link_is_reported():
    client, db = _build(clock=lambda: NOW)
    claimed = _ingest(client)
    plain = _ingest(client, route="/checkout", status=422, selector="[data-testid=apply-promo]")
    db.links = [
        (claimed, "pull_request", "Fix PR", "https://git.example/pr/1", "claimed_fixed",
         "2026-11-29T00:00:00+00:00"),
        (claimed, "ticket", "T-9", "https://tix.example/9", "open", "2026-11-28T00:00:00+00:00"),
    ]
    ov = _overview(client)
    assert ov["headline"]["claimed_unproven"] == 1
    items = {i["shape_id"]: i for g in ov["needs_you"] for i in g["items"]}
    shapes = {s["representative_trace_id"]: s["shape_id"]
              for s in client.get(f"{_PFX}/shapes").json()["shapes"]}
    assert items[shapes[claimed]]["newest_link"] == {
        "kind": "pull_request", "label": "Fix PR", "url": "https://git.example/pr/1",
        "status": "claimed_fixed"}
    assert items[shapes[plain]]["newest_link"] is None
    assert items[shapes[claimed]]["apps"] == [{"id": "a", "name": "a", "count": 1}]
    assert "claimed" not in ov["leadership"]["weeks"][0]
    _prove(client, db, claimed, "2026-11-30T00:00:00+00:00")
    assert _overview(client)["headline"]["claimed_unproven"] == 0


def test_waiting_since_comes_from_the_freeze_the_failed_proof_or_the_first_report():
    client, db = _build()
    ready = _ingest(client)
    bad = _ingest(client, route="/checkout", status=422, selector="[data-testid=apply-promo]")
    wait = _ingest(client, route="/login", status=401, selector="[data-testid=sign-in]")
    for tid in (ready, bad, wait):
        _at(db, tid, "2026-11-20T00:00:00+00:00")
    db.frozen = [(ready, "reproduced", 5, 5)]
    db.frozen_at = {ready: "2026-11-25T00:00:00+00:00"}
    client.post(f"{_PFX}/session/{bad}/verify", json={
        "pre_passed": False, "post_passed": False, **_refereed(client, bad)})
    db.verifications[-1]["created_at"] = "2026-11-27T00:00:00+00:00"
    groups, _ = _groups(client)
    assert groups["ready_for_fix"][0]["waiting_since"] == "2026-11-25T00:00:00+00:00"
    assert groups["proof_failed"][0]["waiting_since"] == "2026-11-27T00:00:00+00:00"
    assert groups["waiting_first_run"][0]["waiting_since"] == "2026-11-20T00:00:00+00:00"


def test_page_annotations_read_by_trace_id_in_chunks_with_no_global_cap(monkeypatch):
    from stepstitch_service import router as router_module
    monkeypatch.setattr(router_module, "_IN_CHUNK", 2)
    client, db = _build(clock=lambda: NOW)
    tids = [_ingest(client, **kw) for kw in _routes(7)]
    for i, tid in enumerate(tids):
        _at(db, tid, f"2026-11-0{i + 1}T00:00:00+00:00")
    db.frozen = [(t, "reproduced", 5, 5) for t in tids]
    db.frozen_at = {t: f"2026-11-1{i}T00:00:00+00:00" for i, t in enumerate(tids)}
    db.links = [(t, "ticket", f"T-{i}", f"https://t.example/{i}", "claimed_fixed",
                 f"2026-11-2{i}T00:00:00+00:00") for i, t in enumerate(tids)]
    ov = _overview(client)
    items = [i for g in ov["needs_you"] for i in g["items"]]
    assert len(items) == 7
    assert ov["headline"]["claimed_unproven"] == 7
    assert sorted(i["newest_link"]["label"] for i in items) == [f"T-{i}" for i in range(7)]
    assert sorted(i["waiting_since"] for i in items) == [
        f"2026-11-1{i}T00:00:00+00:00" for i in range(7)]
    assert db.in_queries and all("LIMIT" not in q for q in db.in_queries)
    assert all(len([p for p in q.split("IN (")[-1].split(")")[0].split(",")]) <= 2
               for q in db.in_queries)


def test_a_store_without_links_or_freeze_times_still_serves_the_overview():
    def wrap(real):
        async def older(query, params=()):
            q = " ".join(query.split())
            if "stepstitch_trace_links" in q or "MAX(frozen_at)" in q:
                raise RuntimeError("no such table: stepstitch_trace_links")
            return await real(query, params)
        return older

    client, _ = _build_reading(wrap)
    _ingest(client)
    ov = _overview(client)
    assert ov["headline"]["claimed_unproven"] is None     # no links table: not a number it can back
    assert ov["needs_you"][0]["items"][0]["newest_link"] is None


# --- first proofs survive retention; claimed counts cover the whole store --------------------

def _purge(db, tid):
    """Retention deletes the trace row and keeps the verification row."""
    del db.traces[tid]
    db.order.remove(tid)


def test_a_first_proof_made_before_the_oldest_stored_report_is_still_the_first_proof():
    client, db = _build(clock=lambda: NOW)
    old = _ingest(client)
    _at(db, old, "2026-10-21T00:00:00+00:00")                  # day -40
    _prove(client, db, old, "2026-10-26T00:00:00+00:00")       # day -35
    _purge(db, old)                                            # its trace is gone, its proof stays
    again = _ingest(client)                                    # the same failure, reported again
    _at(db, again, "2026-11-10T00:00:00+00:00")                # day -20
    _prove(client, db, again, "2026-11-27T00:00:00+00:00")     # proven again
    fine = _ingest(client, route="/other", status=422, selector="[data-testid=other]")
    _at(db, fine, "2026-11-25T00:00:00+00:00")
    _prove(client, db, fine, "2026-11-26T00:00:00+00:00")
    ov = _overview(client)
    lead = ov["leadership"]
    assert lead["covered_since"] == "2026-11-10T00:00:00+00:00"
    # Only the other failure was first proven in the window.
    assert lead["median_report_to_proven_hours"] == 24.0
    assert lead["reports_fixed"] == 1 and ov["headline"]["proven_first_7d"] == 1
    assert [a["proven"] for a in lead["by_app"]] == [1]
    assert sum(w["proven"] or 0 for w in lead["weeks"]) == 1


def test_a_verification_without_its_own_fingerprint_falls_back_to_its_trace():
    client, db = _build(clock=lambda: NOW)
    tid = _ingest(client)
    _at(db, tid, "2026-11-25T00:00:00+00:00")
    _prove(client, db, tid, "2026-11-26T00:00:00+00:00")
    db.verifications[-1]["fingerprint"] = None                 # a row from before it was stored
    assert _overview(client)["leadership"]["median_report_to_proven_hours"] == 24.0
    # Neither a stored fingerprint nor a trace to join: nothing to attribute it to.
    _purge(db, tid)
    _at(db, _ingest(client, route="/x", status=422, selector="[data-testid=x]"),
        "2026-11-01T00:00:00+00:00")
    assert _overview(client)["leadership"]["reports_fixed"] == 0


def test_a_proof_belongs_to_the_failure_not_the_app_of_the_verified_trace():
    client, db = _build(clock=lambda: NOW)
    base = _ingest(client, route="/old", app_id="x")
    _at(db, base, OLD)
    in_x = _ingest(client, app_id="x")
    in_y = _ingest(client, app_id="y")
    _at(db, in_x, "2026-11-27T00:00:00+00:00")
    _at(db, in_y, "2026-11-27T06:00:00+00:00")
    _prove(client, db, in_y, "2026-11-28T00:00:00+00:00")      # proven on the Y trace
    lead = _overview(client, app="x")["leadership"]
    assert lead["reports_fixed"] == 1                          # X's one report
    assert lead["median_report_to_proven_hours"] == 24.0       # from X's first report
    assert {a["id"]: a["proven"] for a in lead["by_app"]} == {"x": 1}
    assert _overview(client, app="y")["leadership"]["reports_fixed"] == 1


def test_claimed_unproven_covers_the_whole_store_not_the_newest_page():
    client, db = _build(clock=lambda: NOW)
    tids = [_ingest(client, app_id="web" if i < 2 else "mobile", **kw)
            for i, kw in enumerate(_routes(3))]
    db.links = [(t, "ticket", "T", "https://t.example/1", "claimed_fixed",
                 "2026-11-20T00:00:00+00:00") for t in tids]
    body = client.get(f"{_PFX}/shapes", params={"limit": 1}).json()
    assert len(body["shapes"]) == 1
    assert body["overview"]["headline"]["claimed_unproven"] == 3
    _prove(client, db, tids[0], "2026-11-28T00:00:00+00:00")
    assert _overview(client)["headline"]["claimed_unproven"] == 2
    assert _overview(client, app="web")["headline"]["claimed_unproven"] == 1
    assert _overview(client, app="mobile")["headline"]["claimed_unproven"] == 1
    # A failure with reports in this app counts, wherever the claimed trace was.
    assert _overview(client, app="nope")["headline"]["claimed_unproven"] == 0
