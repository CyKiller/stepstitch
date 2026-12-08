"""Shared storage-seam suite: one behavior contract, two implementations.

The host consumes storage as three async callables — ``execute`` / ``fetchone`` /
``fetchall`` over generic ``?``-placeholder SQL (contracts/stepstitch.md). This module
holds the implementation-agnostic round-trip that both stores must pass:

- ``server/tests/test_localdb.py`` runs it against the SQLite local store (always);
- ``server/tests/test_pg_integration.py`` runs it against real Postgres (gated on
  ``STEPSTITCH_TEST_DATABASE_URL``).

Not a test module itself — pytest collects nothing here.
"""
import json
import uuid
from datetime import datetime, timedelta, timezone


async def storage_roundtrip(execute, fetchone, fetchall) -> None:
    """Insert/read traces, verifications, agents, config, audit; prove ordering and
    the retention timestamp comparison work through this store."""
    now = datetime.now(timezone.utc)
    tid = str(uuid.uuid4())
    footsteps = json.dumps([{"route": "/x", "type": "api_error"}])

    # Trace insert/read: '?' placeholders, TEXT-stored JSON body.
    await execute(
        "INSERT INTO stepstitch_traces (id, app_id, project_id, user_id, explanation, "
        "footsteps, trace_metadata, consent_version, retention_expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (tid, "demo", "proj-1", "ingest-client", None, footsteps, "{}", None, None, now),
    )
    row = await fetchone(
        "SELECT footsteps, project_id FROM stepstitch_traces WHERE id = ?", (tid,)
    )
    assert json.loads(row[0]) == [{"route": "/x", "type": "api_error"}]
    assert row[1] == "proj-1"

    # Verification round-trip — the run_url column the operator dashboard renders.
    await execute(
        "INSERT INTO stepstitch_verifications (id, trace_id, pre_passed, post_passed, "
        "verdict, fix_ref, run_url, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (str(uuid.uuid4()), tid, False, True, "confirmed_fixed", "PR#9",
         "https://ci.example.com/run/42", now),
    )
    corpus = await fetchall(
        "SELECT trace_id, verdict, run_url FROM stepstitch_verifications "
        "WHERE verdict = ? ORDER BY created_at DESC",
        ("confirmed_fixed",),
    )
    assert len(corpus) == 1
    assert corpus[0][0] == tid
    assert corpus[0][2] == "https://ci.example.com/run/42"

    # Agent row: hash-only credential storage, boolean revoked flag round-trips falsy.
    await execute(
        "INSERT INTO stepstitch_agents (id, name, token_hash, scope, revoked, "
        "created_at, created_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("agent-1", "repro-bot", "hash-1", "read", False, now, "admin"),
    )
    agent = await fetchone(
        "SELECT id, name, scope, revoked FROM stepstitch_agents WHERE token_hash = ?",
        ("hash-1",),
    )
    assert agent[0] == "agent-1" and not agent[3]

    # Config store: per-key JSON, upsert-by-key semantics live above this seam.
    await execute(
        "INSERT INTO stepstitch_config (key, value, updated_at, updated_by) "
        "VALUES (?, ?, ?, ?)",
        ("scrub_overrides", "{}", now, "admin"),
    )
    cfg = await fetchone(
        "SELECT value FROM stepstitch_config WHERE key = ?", ("scrub_overrides",)
    )
    assert cfg[0] == "{}"

    # Audit row round-trips (Reg S-P recordkeeping table).
    await execute(
        "INSERT INTO stepstitch_audit (id, action, actor, detail, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (str(uuid.uuid4()), "stepstitch.verify", "admin", "{}", now),
    )
    audits = await fetchall("SELECT action, actor FROM stepstitch_audit", ())
    assert audits and audits[0][0] == "stepstitch.verify"

    # Ordering: a later trace lists first under ORDER BY created_at DESC — this is what
    # ISO-8601 TEXT timestamps must preserve in the local store.
    tid2 = str(uuid.uuid4())
    await execute(
        "INSERT INTO stepstitch_traces (id, app_id, project_id, user_id, explanation, "
        "footsteps, trace_metadata, consent_version, retention_expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (tid2, "demo", "proj-1", "ingest-client", None, footsteps, "{}", None, None,
         now + timedelta(seconds=5)),
    )
    listed = await fetchall(
        "SELECT id FROM stepstitch_traces ORDER BY created_at DESC LIMIT 2", ()
    )
    assert [r[0] for r in listed] == [tid2, tid]

    # Retention comparison: an expired body is selected by a datetime cutoff param.
    tid3 = str(uuid.uuid4())
    await execute(
        "INSERT INTO stepstitch_traces (id, app_id, project_id, user_id, explanation, "
        "footsteps, trace_metadata, consent_version, retention_expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (tid3, "demo", "proj-1", "ingest-client", None, footsteps, "{}", None,
         now - timedelta(days=1), now - timedelta(days=31)),
    )
    expired = await fetchall(
        "SELECT id FROM stepstitch_traces "
        "WHERE retention_expires_at IS NOT NULL AND retention_expires_at < ?",
        (now,),
    )
    assert [r[0] for r in expired] == [tid3]


async def storage_new_sql(execute, fetchone, fetchall) -> None:
    """The SQL the role views added, run through the real host app on this store.

    The app is driven in-process over ASGI on the caller's event loop, so a Postgres pool
    (bound to that loop) works the same as the SQLite connection. Cases: the /audit keyset
    paging, the agents' last-used read, the posture's 7-day refusal count, the links
    insert/update/list, the events feed over same-instant rows, and the leadership
    aggregates behind /shapes, per-failure proof in /status and the feed, links removed
    with their traces by the purge and the erase, and each token's own last use. The
    caller starts from empty tables.
    """
    import httpx
    from stepstitch_service.events import REPORT_RECEIVED, SETTLE_SECONDS
    from stepstitch_service.host.audit import make_db_audit
    from stepstitch_service.host.auth import build_auth
    from stepstitch_service.host.host import build_app

    admin, ingest = "storage-admin", "storage-ingest"
    get_user_id, require_admin = build_auth(admin, ingest)
    app = build_app(
        get_user_id=get_user_id, require_admin=require_admin, execute=execute,
        fetchone=fetchone, fetchall=fetchall, audit=make_db_audit(execute),
        admin_token=admin, ingest_token=ingest,
        # The cases read the feed right after writing; the host's clock reads a moment
        # past the feed's settle wait so those writes are handed out.
        clock=lambda: datetime.now(timezone.utc) + timedelta(seconds=SETTLE_SECONDS + 1))
    pfx = "/api/stepstitch/v1"
    now = datetime.now(timezone.utc).replace(microsecond=0)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
            transport=transport, base_url="http://t",
            headers={"Authorization": f"Bearer {admin}"}) as http:

        async def trace(tid, when, fingerprint=None, user="u1", app_id="demo"):
            await execute(
                "INSERT INTO stepstitch_traces (id, app_id, project_id, user_id, explanation, "
                "footsteps, trace_metadata, consent_version, retention_expires_at, "
                "created_at, fingerprint) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (tid, app_id, None, user, None, "[]", "{}", None, None, when, fingerprint))

        async def audit_row(rid, action, when, detail="{}"):
            await execute(
                "INSERT INTO stepstitch_audit (id, action, actor, detail, created_at) "
                "VALUES (?, ?, ?, ?, ?)", (rid, action, "a", detail, when))

        # (a) /audit keyset paging: runs of same-instant rows straddle every page boundary.
        seeded = [(f"pg{n:02d}", now - timedelta(minutes=n // 3)) for n in range(11)]
        for rid, when in seeded:
            await audit_row(rid, "storage.page", when)
        expected = [r for r, _ in sorted(seeded, key=lambda p: (p[1], p[0]), reverse=True)]
        seen, cursor = [], None
        for _ in range(10):
            url = f"{pfx}/audit?action=storage.page&limit=4" + (
                f"&before={cursor}" if cursor else "")
            body = (await http.get(url)).json()
            seen += [e["id"] for e in body["entries"]]
            cursor = body["next"]
            if cursor is None:
                break
        assert seen == expected, (seen, expected)

        # (b) last_used: each token's own last_used_at, written on use by the conditional
        # UPDATE (at most once a minute) and read back; null for one never used.
        made = {}
        for name in ("agt-used", "agt-idle"):
            r = await http.post("/admin/agents", json={"name": name, "scope": "repros"})
            assert r.status_code == 200, r.text
            made[name] = r.json()
        used = await http.get(f"{pfx}/events",
                              headers={"Authorization": f"Bearer {made['agt-used']['token']}"})
        assert used.status_code == 200, used.text
        await execute("UPDATE stepstitch_agents SET last_used_at = ? WHERE id = ?",
                      (now - timedelta(hours=1), made["agt-used"]["id"]))
        await execute(   # the statement the host runs: inside a minute it writes nothing
            "UPDATE stepstitch_agents SET last_used_at = ? "
            "WHERE id = ? AND (last_used_at IS NULL OR last_used_at < ?)",
            (now, made["agt-used"]["id"], now - timedelta(hours=2)))
        agents = {a["name"]: a for a in (await http.get("/admin/agents")).json()["agents"]}
        assert agents["agt-used"]["last_used"].startswith((now - timedelta(hours=1))
                                                          .isoformat()[:19])
        assert agents["agt-idle"]["last_used"] is None

        # (c) posture's 7-day scrub refusal count and distinct users.
        await audit_row("rej1", "stepstitch.scrub_reject", now - timedelta(days=1))
        await audit_row("rej2", "stepstitch.scrub_reject", now - timedelta(days=8))
        await trace("ptr1", now - timedelta(hours=2), user="shared")
        await trace("ptr2", now - timedelta(hours=1), user="shared")
        posture = (await http.get("/admin/posture")).json()
        assert posture["scrub_refusals_7d"] == 1
        assert posture["distinct_users"] == 1
        assert posture["last_report_at"].startswith((now - timedelta(hours=1))
                                                    .isoformat()[:19])

        # (d) links: insert, update, list.
        made = (await http.post(f"{pfx}/session/ptr1/links", json={
            "kind": "pull_request", "label": "Fix it",
            "url": "https://git.example.com/acme/app/pull/1"})).json()["link"]
        changed = await http.put(f"{pfx}/links/{made['id']}", json={"status": "closed"})
        assert changed.status_code == 200, changed.text
        listed = (await http.get(f"{pfx}/session/ptr1/links")).json()["links"]
        assert [(x["id"], x["status"]) for x in listed] == [(made["id"], "closed")]

        # (e) events feed: five reports share one instant; pages of two lose none, repeat none.
        stamp = now - timedelta(days=3)
        for i in range(5):
            await trace(f"ev{i}", stamp)
        got, after = [], None
        for _ in range(30):
            body = (await http.get(
                f"{pfx}/events?limit=2" + (f"&after={after}" if after else ""))).json()
            if not body["events"]:
                break
            got += [e["id"] for e in body["events"]]
            after = body["next"]
        assert len(got) == len(set(got))
        assert {f"{REPORT_RECEIVED}:ev{i}" for i in range(5)} <= set(got), got

        # (f) leadership aggregates: MIN/MAX/COUNT per fingerprint on traces, MIN on proofs,
        # and the oldest stored report, read through /shapes.
        fp = json.dumps({"route": "/leader", "diagnostic_type": "api_error",
                         "failing_status": 500, "exception_type": None,
                         "diagnostic_endpoint": None, "terminal_selector": None})
        await trace("ld1", now - timedelta(days=5), fingerprint=fp)
        await trace("ld2", now - timedelta(days=4), fingerprint=fp)
        await execute(
            "INSERT INTO stepstitch_verifications (id, trace_id, pre_passed, post_passed, "
            "verdict, fix_ref, run_url, fingerprint, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("ldv1", "ld1", False, True, "confirmed_fixed", None, None, fp,
             now - timedelta(days=2)))
        shapes = (await http.get(f"{pfx}/shapes")).json()
        leadership = shapes["overview"]["leadership"]
        assert leadership["covered_since"] is not None
        assert leadership["covered_since"].startswith((now - timedelta(days=5))
                                                      .isoformat()[:10])

        # (g) fix.claimed only for a claim no confirmed verification precedes (Decision 3),
        # judged as of the link's update time, so a later proof does not take it back.
        async def proof(vid, tid, when, verdict="confirmed_fixed"):
            await execute(
                "INSERT INTO stepstitch_verifications (id, trace_id, pre_passed, post_passed, "
                "verdict, fix_ref, run_url, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (vid, tid, False, True, verdict, None, None, when))

        async def claim(tid):
            made = await http.post(f"{pfx}/session/{tid}/links", json={
                "kind": "pull_request", "label": "Fix it",
                "url": "https://git.example.com/acme/app/pull/2"})
            assert made.status_code == 200, made.text
            link_id = made.json()["link"]["id"]
            changed = await http.put(f"{pfx}/links/{link_id}",
                                     json={"status": "claimed_fixed"})
            assert changed.status_code == 200, changed.text
            return link_id

        async def claims():
            got, after = [], None
            for _ in range(60):
                body = (await http.get(
                    f"{pfx}/events?limit=200" + (f"&after={after}" if after else ""))).json()
                if not body["events"]:
                    return got
                got += [e["link_id"] for e in body["events"] if e["type"] == "fix.claimed"]
                after = body["next"]
            raise AssertionError("paging did not end")

        await trace("clm-proven", now - timedelta(days=1))
        await proof("clm-v1", "clm-proven", now - timedelta(hours=1))
        after_proof = await claim("clm-proven")
        await trace("clm-open", now - timedelta(days=1))
        before_proof = await claim("clm-open")
        # A later proof on the claimed trace: the claim already given out stays.
        await proof("clm-v2", "clm-open", datetime.now(timezone.utc) + timedelta(minutes=5))
        got = await claims()
        assert before_proof in got, got
        assert after_proof not in got, got

        # (g2) proof is judged per failure: two reports of one bug in two apps, proven on
        # the older; a claim on the newer is not fix.claimed and its status is fixed.
        fp2 = json.dumps({"route": "/per-failure", "diagnostic_type": "api_error",
                          "failing_status": 500, "exception_type": None,
                          "diagnostic_endpoint": None, "terminal_selector": None})
        await trace("pf-a", now - timedelta(days=2), fingerprint=fp2, app_id="web")
        await trace("pf-b", now - timedelta(days=1), fingerprint=fp2, app_id="ios")
        await proof("pf-v1", "pf-a", now - timedelta(hours=3))
        per_failure = await claim("pf-b")
        assert per_failure not in await claims()
        status = (await http.get(f"{pfx}/session/pf-b/status")).json()
        assert status["status"] == "fixed", status

        # (h) the purge and erase-by-user delete the links of the traces they delete.
        await execute(
            "INSERT INTO stepstitch_traces (id, app_id, project_id, user_id, explanation, "
            "footsteps, trace_metadata, consent_version, retention_expires_at, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("gone-expired", "demo", None, "keep-user", None, "[]", "{}", None,
             now - timedelta(days=1), now - timedelta(days=40)))
        await trace("gone-erased", now - timedelta(days=1), user="erase-me")
        for tid in ("gone-expired", "gone-erased"):
            r = await http.post(f"{pfx}/session/{tid}/links", json={
                "kind": "ticket", "label": "Ticket naming a customer",
                "url": "https://tracker.example.com/T-1"})
            assert r.status_code == 200, r.text
        assert (await http.post(f"{pfx}/maintenance/purge-expired")).status_code == 200
        assert (await http.delete(f"{pfx}/session/by-user/erase-me")).status_code == 200
        orphans = await fetchall(
            "SELECT l.id FROM stepstitch_trace_links l WHERE NOT EXISTS ("
            "SELECT 1 FROM stepstitch_traces t WHERE t.id = l.trace_id)")
        assert list(orphans or []) == [], orphans
        kept = await fetchone(
            "SELECT count(*) FROM stepstitch_trace_links WHERE trace_id = ?", ("ptr1",))
        assert int(kept[0]) == 1
