"""The events feed: what changed, for tools that poll.

Runs the real router over a real SQLite store so the SQL itself is exercised. How an agent
token reaches the route (scope table, outbound guard) is proved against the real host in
``server/tests/test_events_host.py``.
"""
import base64
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from stepstitch_service import create_stepstitch_router, generate_playwright_test
from stepstitch_service.events import (
    EVENT_TYPES,
    SETTLE_SECONDS,
    STAGE_OF,
    CursorError,
    decode_cursor,
    encode_cursor,
)
from stepstitch_service.host.audit import make_db_audit
from stepstitch_service.host.localdb import build_local_db_callables, connect_local
from stepstitch_service.report_status import as_utc

_PFX = "/api/stepstitch/v1"
BASE_KEYS = {"id", "type", "at", "trace_id", "app_id", "stage"}
LINK_KEYS = BASE_KEYS | {"link_id", "status"}


# Two failures, as the board keys them: a structural fingerprint each.
FP_A = json.dumps({"route": "/transfer", "diagnostic_type": "api_error",
                   "failing_status": 500, "exception_type": None,
                   "diagnostic_endpoint": None, "terminal_selector": None})
FP_B = json.dumps({"route": "/login", "diagnostic_type": "api_error",
                   "failing_status": 401, "exception_type": None,
                   "diagnostic_endpoint": None, "terminal_selector": None})


class Store:
    def __init__(self, tmp_path, clock=None):
        self.conn = connect_local(tmp_path / "events.db")
        execute, fetchone, fetchall = build_local_db_callables(self.conn)
        router = create_stepstitch_router(
            get_user_id=lambda: "user-1", require_admin=lambda: {"user_id": "admin-1"},
            execute=execute, fetchone=fetchone, fetchall=fetchall,
            audit=make_db_audit(execute), generate_playwright_test=generate_playwright_test,
            clock=clock)
        app = FastAPI()
        app.include_router(router, prefix="/api")
        self.client = TestClient(app)

    def trace(self, tid, at, app="web", fingerprint=None):
        self.conn.execute(
            "INSERT INTO stepstitch_traces (id, app_id, user_id, footsteps, trace_metadata, "
            "created_at, fingerprint) VALUES (?, ?, 'u', '[]', '{}', ?, ?)",
            (tid, app, at, fingerprint))

    def frozen(self, tid, at, red="reproduced"):
        self.conn.execute(
            "INSERT INTO stepstitch_frozen_repros (trace_id, script, sha256, red_verdict, "
            "frozen_at) VALUES (?, 's', 'h', ?, ?)", (tid, red, at))

    def verification(self, vid, tid, verdict, at):
        self.conn.execute(
            "INSERT INTO stepstitch_verifications (id, trace_id, pre_passed, post_passed, "
            "verdict, evidence_grade, created_at) VALUES (?, ?, 0, 0, ?, 'asserted', ?)",
            (vid, tid, verdict, at))

    def link(self, lid, tid, status, at, label="SECRET label", url="https://x.example.com/9"):
        self.conn.execute(
            "INSERT INTO stepstitch_trace_links (id, trace_id, kind, label, url, status, "
            "created_by, created_at, updated_at) VALUES (?, ?, 'ticket', ?, ?, ?, 'a', ?, ?)",
            (lid, tid, label, url, status, at, at))

    def get(self, **params):
        return self.client.get(f"{_PFX}/events", params=params)


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path)
    yield s
    s.conn.close()


def _seed_all_types(s):
    s.trace("t1", "2026-12-03T09:00:00+00:00")
    s.frozen("t1", "2026-12-03T09:01:00+00:00")
    s.link("l1", "t1", "claimed_fixed", "2026-12-03T09:02:00+00:00")
    s.verification("v1", "t1", "confirmed_fixed", "2026-12-03T09:03:00+00:00")
    s.verification("v2", "t1", "not_fixed", "2026-12-03T09:04:00+00:00")


def test_events_come_in_time_order_with_a_stable_cursor(store):
    store.trace("t2", "2026-12-03T09:05:00+00:00")
    _seed_all_types(store)
    body = store.get().json()
    assert [e["type"] for e in body["events"]] == [
        "report.received", "test.failed_as_reported", "fix.claimed", "link.updated",
        "fix.verified", "fix.failed_proof", "report.received"]
    assert [e["at"] for e in body["events"]] == sorted(e["at"] for e in body["events"])
    assert store.get().json() == body                      # reading does not move anything
    assert decode_cursor(body["next"]) == (as_utc("2026-12-03T09:05:00+00:00"),
                                           "report.received:t2")
    assert store.get(after=body["next"]).json() == {"events": [], "next": None}


def test_a_second_page_continues_without_repeats(store):
    for n in range(7):
        store.trace(f"t{n}", f"2026-12-03T09:0{n}:00+00:00")
    seen, cursor = [], None
    for _ in range(10):
        params = {"limit": 3, **({"after": cursor} if cursor else {})}
        body = store.get(**params).json()
        if not body["events"]:
            break
        seen += [e["id"] for e in body["events"]]
        cursor = body["next"]
    assert seen == [f"report.received:t{n}" for n in range(7)]


def test_two_events_in_the_same_second_are_both_returned_once(store):
    same = "2026-12-03T09:00:00+00:00"
    store.trace("a", same)
    store.trace("b", same)
    store.trace("c", same)
    first = store.get(limit=1).json()
    second = store.get(limit=1, after=first["next"]).json()
    third = store.get(limit=5, after=second["next"]).json()
    ids = [e["id"] for page in (first, second, third) for e in page["events"]]
    assert ids == ["report.received:a", "report.received:b", "report.received:c"]


def test_stored_timestamps_in_mixed_text_forms_still_order_and_resume(store):
    store.trace("a", "2026-12-03T09:00:00")                  # no offset, no fraction
    store.trace("b", "2026-12-03T09:00:00.500000+00:00")
    store.trace("c", "2026-12-03T09:00:01+00:00")
    first = store.get(limit=2).json()
    rest = store.get(after=first["next"]).json()
    ids = [e["id"] for e in first["events"] + rest["events"]]
    assert ids == ["report.received:a", "report.received:b", "report.received:c"]


def test_a_cursor_for_purged_rows_resumes_at_the_next_event(store):
    for n in range(4):
        store.trace(f"t{n}", f"2026-12-03T09:0{n}:00+00:00")
    cursor = store.get(limit=2).json()["next"]              # points at t1
    store.conn.execute("DELETE FROM stepstitch_traces WHERE id IN ('t0', 't1')")
    body = store.get(after=cursor).json()
    assert [e["id"] for e in body["events"]] == ["report.received:t2", "report.received:t3"]


@pytest.mark.parametrize("cursor", [
    "not-a-cursor", "!!!", "%%%%", base64.urlsafe_b64encode(b"no-separator").decode(),
    base64.urlsafe_b64encode(b"not a time|x").decode(),
    base64.urlsafe_b64encode(b"2026-12-03T09:00:00+00:00|").decode(),
    base64.urlsafe_b64encode(b"\xff\xfe|\xff").decode()])
def test_a_garbage_cursor_is_a_plain_400(store, cursor):
    r = store.get(after=cursor)
    assert r.status_code == 400
    assert r.json()["detail"] == "after is not a cursor this feed gave out"
    with pytest.raises(CursorError):
        decode_cursor(cursor)


def test_the_limit_is_bounded(store):
    assert store.get(limit=0).status_code == 422
    assert store.get(limit=201).status_code == 422
    assert store.get(limit=200).status_code == 200


def test_events_carry_no_report_text(store):
    _seed_all_types(store)
    store.verification("v3", "t1", "tests_modified", "2026-12-03T09:05:00+00:00")
    store.link("l2", "t1", "open", "2026-12-03T09:06:00+00:00")
    events = store.get().json()["events"]
    assert {e["type"] for e in events} == set(EVENT_TYPES)
    for e in events:
        assert set(e) == (LINK_KEYS if e["type"] in ("link.updated", "fix.claimed")
                          else BASE_KEYS), e
        assert e["stage"] == STAGE_OF[e["type"]]
        assert e["app_id"] == "web" and e["trace_id"] == "t1"
    assert "SECRET" not in json.dumps(events) and "x.example.com" not in json.dumps(events)
    assert {e["status"] for e in events if "status" in e} == {"claimed_fixed", "open"}


def test_fix_claimed_comes_from_a_claimed_link(store):
    store.trace("t1", "2026-12-03T09:00:00+00:00")
    store.link("open1", "t1", "open", "2026-12-03T09:01:00+00:00")
    store.link("done1", "t1", "claimed_fixed", "2026-12-03T09:02:00+00:00")
    store.link("shut1", "t1", "closed", "2026-12-03T09:03:00+00:00")
    claimed = [e for e in store.get().json()["events"] if e["type"] == "fix.claimed"]
    assert [(e["id"], e["link_id"], e["status"]) for e in claimed] == [
        ("fix.claimed:done1", "done1", "claimed_fixed")]


def test_failed_proof_events_cover_held_out_failed_tests_modified_and_not_fixed(store):
    store.trace("t1", "2026-12-03T09:00:00+00:00")
    for n, verdict in enumerate(["held_out_failed", "tests_modified", "not_fixed",
                                 "confirmed_fixed", "repro_mismatch", "not_reproduced",
                                 "reproduced_unfixed", "unverified_template"]):
        store.verification(f"v{n}", "t1", verdict, f"2026-12-03T09:0{n + 1}:00+00:00")
    events = store.get().json()["events"]
    failed = [e["id"] for e in events if e["type"] == "fix.failed_proof"]
    assert failed == ["fix.failed_proof:v0", "fix.failed_proof:v1", "fix.failed_proof:v2"]
    verified = [e for e in events if e["type"] == "fix.verified"]
    assert [e["id"] for e in verified] == ["fix.verified:v3"]
    assert verified[0]["stage"] == "fixed"
    assert {e["stage"] for e in events if e["type"] == "fix.failed_proof"} == {"fix_failed"}


def test_only_a_reproduced_red_counts_as_failing_as_reported(store):
    for tid in ("a", "b", "c"):
        store.trace(tid, "2026-12-03T09:00:00+00:00")
    store.frozen("a", "2026-12-03T09:01:00+00:00", red="reproduced")
    store.frozen("b", "2026-12-03T09:01:00+00:00", red="not_reproduced")
    store.frozen("c", "2026-12-03T09:01:00+00:00", red=None)
    got = [e["trace_id"] for e in store.get().json()["events"]
           if e["type"] == "test.failed_as_reported"]
    assert got == ["a"]


def test_a_store_without_the_links_table_still_serves_the_rest(store):
    store.trace("t1", "2026-12-03T09:00:00+00:00")
    store.conn.execute("DROP TABLE stepstitch_trace_links")
    assert [e["type"] for e in store.get().json()["events"]] == ["report.received"]


def test_a_store_without_the_referee_columns_still_serves_the_rest(tmp_path):
    s = Store(tmp_path)
    s.trace("t1", "2026-12-03T09:00:00+00:00")
    s.conn.execute("ALTER TABLE stepstitch_frozen_repros DROP COLUMN red_verdict")
    assert [e["type"] for e in s.get().json()["events"]] == ["report.received"]
    s.conn.close()


def test_the_cursor_round_trips_an_awkward_id():
    at = as_utc("2026-12-03T09:00:00+00:00")
    for awkward in ("link.updated:a|b=c", "link.updated:a~b~c"):
        assert decode_cursor(encode_cursor(at, awkward)) == (at, awkward)




def _paged(store, limit):
    ids, cursor = [], None
    for _ in range(500):
        params = {"limit": limit, **({"after": cursor} if cursor else {})}
        body = store.get(**params).json()
        if not body["events"]:
            return ids
        ids += [e["id"] for e in body["events"]]
        cursor = body["next"]
    raise AssertionError("paging did not end")


def test_same_instant_rows_of_one_source_are_not_lost_when_paging_at_limit_one(store):
    same = "2026-12-03T09:00:00+00:00"
    store.trace("t1", "2026-12-03T08:00:00+00:00")
    store.trace("t2", "2026-12-03T08:00:00+00:00")
    # The proof is on another trace: on t1 it would make the two claims not claims at all.
    store.verification("a", "t2", "confirmed_fixed", same)
    store.verification("b", "t1", "not_fixed", same)
    store.link("x", "t1", "claimed_fixed", same)
    store.link("y", "t1", "claimed_fixed", same)
    whole = [e["id"] for e in store.get(limit=200).json()["events"]]
    assert len(whole) == 8
    assert _paged(store, 1) == whole


def test_paging_at_any_limit_equals_one_page_under_heavy_timestamp_collisions(store):
    import random
    rng = random.Random(20261203)
    stamps = [f"2026-12-03T09:00:0{n}+00:00" for n in range(4)]
    verdicts = ["confirmed_fixed", "not_fixed", "held_out_failed", "tests_modified",
                "repro_mismatch", "reproduced_unfixed"]
    statuses = ["open", "claimed_fixed", "closed"]
    for n in range(10):
        store.trace(f"t{n:02d}", rng.choice(stamps))
    for n in range(10):
        if rng.random() < 0.8:
            store.frozen(f"t{n:02d}", rng.choice(stamps))
    for n in range(14):
        store.verification(f"v{n:02d}", f"t{rng.randrange(10):02d}",
                           rng.choice(verdicts), rng.choice(stamps))
    for n in range(14):
        store.link(f"l{n:02d}", f"t{rng.randrange(10):02d}", rng.choice(statuses),
                   rng.choice(stamps))
    whole = [e["id"] for e in store.get(limit=200).json()["events"]]
    assert len(whole) == len(set(whole)) > 30
    for limit in range(1, 8):
        assert _paged(store, limit) == whole, limit


def test_a_cursor_at_the_start_of_time_is_a_plain_400(store):
    year_one = "0001-01-01T00:00:00.000000Z~report.received:x"
    with pytest.raises(CursorError):
        decode_cursor(year_one)
    r = store.get(after=year_one)
    assert r.status_code == 400


# --- the cursor and the outbound guard (agents read this feed through it) ---------------

_UUIDS = ["3f2b8c1e-9a4d-4e7b-8c2f-1d6a5b9e0c47", "b71e0f3a-2c58-4d96-a0e1-7f4c3b2d9e85"]


def test_the_cursor_is_plain_text_that_names_only_the_last_event():
    at = as_utc("2026-12-03T09:00:00.250000+00:00")
    cursor = encode_cursor(at, f"link.updated:{_UUIDS[0]}")
    assert cursor == f"2026-12-03T09:00:00.250000Z~link.updated:{_UUIDS[0]}"
    assert decode_cursor(cursor) == (at, f"link.updated:{_UUIDS[0]}")
    # Safe in a query string as it is: no '+', '/', '=', '&', '#' or space to encode.
    assert not set(cursor) & set("+/=&#? %")


def test_a_page_with_its_cursor_passes_the_outbound_guard_untouched(store):
    """The guard runs the high-entropy detector over every value an agent reads. A
    base64 cursor was redacted by it, so an agent could not page. The plain cursor is
    made of the same time and id the page already shows, so it passes as they do."""
    from stepstitch_service.egress import guard_outbound

    store.trace(_UUIDS[0], "2026-12-03T09:00:00.123456+00:00")
    store.link(_UUIDS[1], _UUIDS[0], "claimed_fixed", "2026-12-03T09:00:01.654321+00:00")
    body = store.get().json()
    assert body["next"]
    guarded, report = guard_outbound(body)
    assert report["kinds"] == {}, report
    assert guarded == body
    assert store.get(after=guarded["next"]).json() == {"events": [], "next": None}


def test_the_guard_still_redacts_a_high_entropy_value_under_the_cursor_key():
    """No key, path or shape is exempt: a secret placed where a cursor goes is redacted."""
    from stepstitch_service.egress import guard_outbound

    secret = "Kq8vZ2mXr4TnB7wLp3YsHd9FcJ6gA1eU"
    old_style = base64.urlsafe_b64encode(
        f"2026-12-03T09:00:00+00:00|link.updated:{_UUIDS[0]}".encode()).decode().rstrip("=")
    for value in (secret, old_style, f"2026-12-03T09:00:00.000000Z~{secret}"):
        guarded, report = guard_outbound({"events": [], "next": value})
        assert report["kinds"] == {"high_entropy": 1}, (value, report)
        assert secret not in json.dumps(guarded) and old_style not in json.dumps(guarded)


# --- claimed means no confirmed verification yet (spec Decision 3) ---------------------

def _claims(store):
    return [e["id"] for e in store.get().json()["events"] if e["type"] == "fix.claimed"]


def test_a_claim_after_a_confirmed_proof_is_not_a_fix_claimed(store):
    store.trace("t1", "2026-12-03T09:00:00+00:00")
    store.verification("v1", "t1", "confirmed_fixed", "2026-12-03T09:01:00+00:00")
    store.link("l1", "t1", "claimed_fixed", "2026-12-03T09:02:00+00:00")
    events = store.get().json()["events"]
    assert [e["type"] for e in events] == ["report.received", "fix.verified", "link.updated"]
    assert _claims(store) == []


def test_a_claim_at_the_same_instant_as_the_proof_is_not_a_fix_claimed(store):
    same = "2026-12-03T09:01:00+00:00"
    store.trace("t1", "2026-12-03T09:00:00+00:00")
    store.verification("v1", "t1", "confirmed_fixed", same)
    store.link("l1", "t1", "claimed_fixed", same)
    assert _claims(store) == []


def test_a_claim_before_any_proof_is_a_fix_claimed_and_stays_one(store):
    store.trace("t1", "2026-12-03T09:00:00+00:00")
    store.link("l1", "t1", "claimed_fixed", "2026-12-03T09:01:00+00:00")
    first = store.get().json()
    assert _claims(store) == ["fix.claimed:l1"]
    # A proof arriving later does not take back an event already given out, nor move it.
    store.verification("v1", "t1", "confirmed_fixed", "2026-12-03T09:02:00+00:00")
    store.verification("v2", "t1", "not_fixed", "2026-12-03T09:03:00+00:00")
    again = store.get().json()["events"]
    assert again[:len(first["events"])] == first["events"]
    assert [e["id"] for e in store.get(after=first["next"]).json()["events"]] == [
        "fix.verified:v1", "fix.failed_proof:v2"]


def test_only_a_confirmed_proof_stops_a_claim(store):
    store.trace("t1", "2026-12-03T09:00:00+00:00")
    store.verification("v1", "t1", "not_fixed", "2026-12-03T09:01:00+00:00")
    store.verification("v2", "t1", "tests_modified", "2026-12-03T09:02:00+00:00")
    store.link("l1", "t1", "claimed_fixed", "2026-12-03T09:03:00+00:00")
    assert _claims(store) == ["fix.claimed:l1"]


def test_a_proof_of_another_failure_does_not_stop_a_claim(store):
    store.trace("t1", "2026-12-03T09:00:00+00:00", fingerprint=FP_A)
    store.trace("t2", "2026-12-03T09:00:00+00:00", fingerprint=FP_B)
    store.trace("t3", "2026-12-03T09:00:00+00:00")             # no usable fingerprint
    store.verification("v1", "t2", "confirmed_fixed", "2026-12-03T09:01:00+00:00")
    store.verification("v2", "t3", "confirmed_fixed", "2026-12-03T09:01:00+00:00")
    store.link("l1", "t1", "claimed_fixed", "2026-12-03T09:02:00+00:00")
    assert _claims(store) == ["fix.claimed:l1"]


def test_a_proof_of_another_report_of_the_same_failure_stops_a_later_claim(store):
    # Three reports of one bug, in two apps. A claim on c before any proof is fix.claimed;
    # then the bug is proven on a, and a claim on b after that is not.
    store.trace("a", "2026-12-03T09:00:00+00:00", app="web", fingerprint=FP_A)
    store.trace("b", "2026-12-03T09:00:30+00:00", app="ios", fingerprint=FP_A)
    store.trace("c", "2026-12-03T09:00:40+00:00", app="ios", fingerprint=FP_A)
    store.link("l0", "c", "claimed_fixed", "2026-12-03T09:00:45+00:00")
    first = store.get().json()
    assert _claims(store) == ["fix.claimed:l0"]
    store.verification("v1", "a", "confirmed_fixed", "2026-12-03T09:01:00+00:00")
    store.link("l1", "b", "claimed_fixed", "2026-12-03T09:02:00+00:00")
    # The earlier claim stays where it was given out; the later one is only a link update.
    assert _claims(store) == ["fix.claimed:l0"]
    again = store.get().json()["events"]
    assert again[:len(first["events"])] == first["events"]
    assert [e["id"] for e in store.get(after=first["next"]).json()["events"]] == [
        "fix.verified:v1", "link.updated:l1"]


def test_a_proof_kept_after_its_report_was_purged_still_stops_a_claim(store):
    store.trace("a", "2026-12-03T09:00:00+00:00", fingerprint=FP_A)
    store.trace("b", "2026-12-03T09:00:30+00:00", fingerprint=FP_A)
    store.conn.execute(
        "INSERT INTO stepstitch_verifications (id, trace_id, pre_passed, post_passed, "
        "verdict, evidence_grade, fingerprint, created_at) "
        "VALUES ('v1', 'a', 0, 1, 'confirmed_fixed', 'asserted', ?, ?)",
        (FP_A, "2026-12-03T09:01:00+00:00"))
    store.conn.execute("DELETE FROM stepstitch_traces WHERE id = 'a'")   # retention
    store.link("l1", "b", "claimed_fixed", "2026-12-03T09:02:00+00:00")
    assert _claims(store) == []


# --- an event is handed out only once it has settled ---------------------------------

class Clock:
    def __init__(self, at):
        self.at = at

    def __call__(self):
        return self.at


def test_a_row_that_commits_after_a_later_stamped_row_was_read_is_still_delivered(tmp_path):
    # The review's reproduction: a request stamps first and commits second.
    t = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)
    clock = Clock(t + timedelta(milliseconds=10))
    s = Store(tmp_path, clock=clock)
    try:
        s.trace("t-fast", t.isoformat())
        first = s.get().json()
        s.trace("t-slow", (t - timedelta(milliseconds=40)).isoformat())
        clock.at = t + timedelta(seconds=SETTLE_SECONDS + 1)
        cursor = {"after": first["next"]} if first["next"] else {}
        rest = s.get(**cursor).json()
        got = [e["id"] for e in first["events"] + rest["events"]]
        assert got == ["report.received:t-slow", "report.received:t-fast"]
    finally:
        s.conn.close()


def test_an_event_younger_than_the_settle_wait_is_held_back_then_delivered(tmp_path):
    t = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)
    clock = Clock(t)
    s = Store(tmp_path, clock=clock)
    try:
        s.trace("old", (t - timedelta(seconds=SETTLE_SECONDS)).isoformat())
        s.trace("new", (t - timedelta(seconds=SETTLE_SECONDS - 1)).isoformat())
        first = s.get().json()
        assert [e["id"] for e in first["events"]] == ["report.received:old"]
        clock.at = t + timedelta(seconds=1)
        assert [e["id"] for e in s.get(after=first["next"]).json()["events"]] == [
            "report.received:new"]
    finally:
        s.conn.close()


def test_a_reproduced_red_without_run_counts_still_emits_the_event(store):
    for tid in ("a", "b"):
        store.trace(tid, "2026-12-03T09:00:00+00:00")
    store.frozen("a", "2026-12-03T09:01:00+00:00", red="reproduced")   # red_runs, red_failures NULL
    store.frozen("b", "2026-12-03T09:01:00+00:00", red=None)
    got = [e["trace_id"] for e in store.get().json()["events"]
           if e["type"] == "test.failed_as_reported"]
    assert got == ["a"]
    row = store.conn.execute(
        "SELECT * FROM stepstitch_frozen_repros WHERE trace_id = 'a'").fetchone()
    assert None in row      # the unwritten referee columns really are NULL


def test_every_feed_read_is_audited_without_text(store):
    store.trace("t1", "2026-12-03T09:00:00+00:00")
    cursor = store.get().json()["next"]
    store.get(after=cursor)
    rows = store.conn.execute(
        "SELECT action, detail FROM stepstitch_audit WHERE action = 'stepstitch.events_read' "
        "ORDER BY created_at").fetchall()
    details = [json.loads(r[1]) for r in rows]
    assert details == [{"after": False, "count": 1}, {"after": True, "count": 0}]
