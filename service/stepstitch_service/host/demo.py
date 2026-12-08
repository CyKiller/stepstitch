"""The public demo console: the real operator UI, over synthetic data, with no credentials.

Everything about StepStitch is invisible until someone deploys it, which is a bad way to
evaluate a product whose entire claim is about what it *shows* you. This mounts a second,
credential-free copy of the console at ``/demo`` — the **same** ``DASHBOARD_HTML``, driven by
the **same** ``create_stepstitch_router``, so it cannot drift from the real thing. What
changes is only what sits underneath it: an immutable in-memory dataset instead of Postgres.

Three independent reasons it cannot mutate anything:

1. ``_ReadOnlyStore.execute`` does nothing at all — there is no write path to reach.
2. A middleware refuses any method other than GET/HEAD, except the two draft-preview POSTs
   the console needs (which are pure functions of the trace and write nothing).
3. It is a separate sub-application with its own dependency overrides, so the production
   ``/api`` and ``/admin`` routes keep their real auth. Nothing here loosens them.

The dataset is built by ``scripts/build_demo_dataset.py`` from the real pipeline and
committed at ``server/demo_dataset.json``.
"""
from __future__ import annotations

import json
import pathlib
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse

from stepstitch_service import create_stepstitch_router, generate_playwright_test
from stepstitch_service.app_labels import AppLabels
from stepstitch_service.evidence import ASSERTED
from stepstitch_service.execution import execution_summary
from stepstitch_service.profiles import load_profile
from stepstitch_service.repro_config import ReproConfig, readiness

from .dashboard import DASHBOARD_HTML
from .fonts import GEIST_SANS_WOFF2_B64
from .posture import posture as build_posture

DATASET_PATH = pathlib.Path(__file__).resolve().parent / "demo_dataset.json"

# The app under test that the demo's generated reproductions point at. Fictional on purpose:
# it must never be a URL anyone could actually be pointed at.
DEMO_BASE_URL = "https://demo-bank.example.test"

# POSTs the console makes that are pure previews — they compute a draft from a trace and
# store nothing. Everything else is refused regardless of method.
# Only POST, and only to exactly these two routes: a path that merely ends in the suffix
# (a user id of "export-preview", say) is not one of them.
_PREVIEW_ROUTE = re.compile(
    r"(?:/[^/]+)*/session/[^/]+/(?:financial-services-)?export-preview")


def _is_preview_post(method: str, path: str) -> bool:
    return method == "POST" and _PREVIEW_ROUTE.fullmatch(path) is not None


def _when(value: Any) -> datetime:
    """A stored time (ISO text, or a datetime a query passed in) as an aware UTC datetime."""
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(
        str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _marks(q: str, start: str) -> int:
    """How many ``?`` the parenthesised list that follows ``start`` holds."""
    return q.split(start, 1)[1].split(")", 1)[0].count("?")


# Exact (whitespace-normalised) trace-row reads and the dataset columns each returns. Matched
# whole, never by prefix, so a longer future query is not answered with the wrong shape.
_TRACE_ROW_READS: Dict[str, Tuple[str, ...]] = {
    "SELECT footsteps, project_id, trace_metadata FROM stepstitch_traces WHERE id = ?":
        ("footsteps", "project_id", "trace_metadata"),
    "SELECT footsteps, project_id FROM stepstitch_traces WHERE id = ?":
        ("footsteps", "project_id"),
    "SELECT footsteps, explanation, user_id, project_id, created_at "
    "FROM stepstitch_traces WHERE id = ?":
        ("footsteps", "explanation", "user_id", "project_id", "created_at"),
    "SELECT user_id, created_at, fingerprint FROM stepstitch_traces WHERE id = ?":
        ("user_id", "created_at", "fingerprint"),
    "SELECT footsteps FROM stepstitch_traces WHERE id = ?": ("footsteps",),
    "SELECT trace_metadata FROM stepstitch_traces WHERE id = ?": ("trace_metadata",),
}

# Reads the sample answers with nothing, because it holds no such rows: it records no frozen
# reproductions, no stored diagnostics and no fixed commit. Exact text, so anything else (a new
# query, or a longer one) is recorded as unanswered instead.
KNOWN_EMPTY_READS = frozenset({
    # stored diagnostics, and the execution envelope read from them
    "SELECT diagnostics_json FROM stepstitch_diagnostics WHERE trace_id = ? "
    "ORDER BY created_at DESC LIMIT 1",
    "SELECT execution_envelope_sha256 FROM stepstitch_diagnostics WHERE trace_id = ? "
    "ORDER BY created_at DESC LIMIT 1",
    # frozen reproductions: the per-trace status read, the agent packet's read, the fix-proof
    # read (its full column list), and the newest-first list
    "SELECT red_verdict, frozen_at FROM stepstitch_frozen_repros WHERE trace_id = ?",
    "SELECT sha256, execution_envelope_sha256, red_runs, red_failures, "
    "held_out_red_verdict FROM stepstitch_frozen_repros WHERE trace_id = ?",
    "SELECT sha256, red_verdict, red_signature, frozen_at, frozen_by, "
    "execution_envelope_sha256, execution_envelope_json, red_runs, red_failures "
    "FROM stepstitch_frozen_repros WHERE trace_id = ?",
    "SELECT trace_id, red_verdict, red_runs, red_failures, held_out_red_verdict "
    "FROM stepstitch_frozen_repros ORDER BY frozen_at DESC LIMIT ?",
    # a fix with a recorded commit: the sample's rows carry none, so fix-proof answers 409
    "SELECT pre_passed, post_passed, verdict, fix_ref, evidence_grade, base_commit, "
    "fixed_commit, verified_by, fingerprint, runs, runs_passed, held_out_result "
    "FROM stepstitch_verifications WHERE trace_id = ? AND fixed_commit IS NOT NULL "
    "ORDER BY created_at DESC LIMIT 1",
})


def load_dataset(path: pathlib.Path = DATASET_PATH) -> Dict[str, Any]:
    return json.loads(path.read_text())


class _ReadOnlyStore:
    """Serves the router's queries from memory. ``execute`` is a no-op by construction.

    The router speaks a small, fixed set of SQL statements (all of them ``?``-placeholder
    reads). This answers those and nothing else: an unrecognised query returns empty rather
    than guessing, so a new query surfaces as a visibly missing panel rather than as
    plausible-looking fabricated data.
    """

    def __init__(self, dataset: Dict[str, Any], *, strict: bool = False) -> None:
        self.traces: List[Dict[str, Any]] = list(dataset.get("traces", []))
        self.verifications: List[Dict[str, Any]] = list(dataset.get("verifications", []))
        self.audit: List[Dict[str, Any]] = list(dataset.get("audit", []))
        self.links: List[Dict[str, Any]] = list(dataset.get("trace_links", []))
        self.app_labels: Dict[str, Any] = dict(dataset.get("app_labels") or {})
        self._by_id = {t["id"]: t for t in self.traces}
        # Newest first, matching every ORDER BY created_at DESC in the router.
        self._traces_desc = sorted(self.traces, key=lambda t: t["created_at"], reverse=True)
        self._verifs_desc = sorted(
            self.verifications, key=lambda v: v["created_at"], reverse=True)
        self.writes_attempted = 0
        # A read no branch answers is recorded here (and raises when ``strict``), unless it
        # is one of the reads named in KNOWN_EMPTY_READS.
        self.unanswered: Set[str] = set()
        self.strict = strict

    def _miss(self, q: str, empty: Any) -> Any:
        """Answer a read the store has no branch for. The known-empty reads get ``empty``;
        anything else is recorded and, under test, raises."""
        if q in KNOWN_EMPTY_READS:
            return empty
        self.unanswered.add(q)
        if self.strict:
            raise LookupError(f"the sample store has no answer for: {q}")
        return empty

    async def execute(self, query: str, params: Tuple = ()) -> None:
        # Demo data is immutable. Count attempts so a test can assert none happen.
        self.writes_attempted += 1

    async def fetchone(self, query: str, params: Tuple = ()) -> Optional[Tuple]:
        q = " ".join(query.split())
        if q.startswith("SELECT count(*) FROM stepstitch_audit WHERE action = ?"):
            since = _when(params[1])
            return (sum(1 for a in self.audit if a["action"] == params[0]
                        and _when(a["created_at"]) >= since),)
        if q.startswith("SELECT count(*)"):
            table = q.split("FROM ")[1].split()[0]
            counts = {"stepstitch_traces": len(self.traces),
                      "stepstitch_audit": len(self.audit),
                      "stepstitch_verifications": len(self.verifications),
                      "stepstitch_agents": 0}
            if table not in counts or q != f"SELECT count(*) FROM {table}":
                return self._miss(q, (0,))
            return (counts[table],)
        if "FROM stepstitch_config" in q:
            # The one operator override the sample records: its app names.
            if params and params[0] == "app_labels":
                return (json.dumps(self.app_labels),) if self.app_labels else None
            return self._miss(q, None)
        if q.startswith("SELECT MAX(created_at) FROM stepstitch_traces"):
            return (max((t["created_at"] for t in self.traces), key=_when, default=None),)
        if q.startswith("SELECT COUNT(DISTINCT user_id) FROM stepstitch_traces"):
            return (len({t["user_id"] for t in self.traces}),)
        if q.startswith("SELECT id, trace_id, kind, label, url, status, created_by, "
                        "created_at, updated_at FROM stepstitch_trace_links WHERE id = ?"):
            link = next((lk for lk in self.links if lk["id"] == params[0]), None)
            return self._link_tuple(link) if link else None
        if q.startswith("SELECT verdict, fix_ref, run_url, evidence_grade "
                        "FROM stepstitch_verifications"):
            for v in self._verifs_desc:
                if v["trace_id"] == params[0]:
                    return (v["verdict"], v["fix_ref"], v["run_url"],
                            v.get("evidence_grade", ASSERTED))
            return None

        columns = _TRACE_ROW_READS.get(q)
        if columns is not None:
            row = self._by_id.get(params[0]) if params else None
            return None if row is None else tuple(row[c] for c in columns)
        return self._miss(q, None)

    @staticmethod
    def _link_tuple(lk: Dict[str, Any]) -> Tuple:
        return (lk["id"], lk["trace_id"], lk["kind"], lk["label"], lk["url"], lk["status"],
                lk["created_by"], lk["created_at"], lk["updated_at"])

    def _audit_page(self, q: str, params: Tuple) -> List[Tuple]:
        """The audit read with its optional ``action`` filter and ``before`` cursor, newest
        first on the pair (created_at, id), as the router asks for it."""
        rest = list(params)
        rows = self.audit
        if "action = ?" in q:
            action = rest.pop(0)
            rows = [a for a in rows if a["action"] == action]
        if "created_at < ?" in q:
            when, _, last_id = rest.pop(0), rest.pop(0), rest.pop(0)
            rows = [a for a in rows if (_when(a["created_at"]), a["id"]) < (when, last_id)]
        limit = int(rest[-1]) if rest else 50
        rows = sorted(rows, key=lambda a: (_when(a["created_at"]), a["id"]), reverse=True)
        return [(a["id"], a["action"], a["actor"], a["detail"], a["created_at"])
                for a in rows[:limit]]

    def _event_rows(self, q: str, params: Tuple) -> List[Tuple]:
        """One source of the events feed: (id, trace id, ..., time) rows sorted by (time, id)
        with the optional lower time bound, the upper (settle) bound, LIMIT and OFFSET the
        feed reads with."""
        rest = list(params)
        app_of = {t["id"]: t["app_id"] for t in self.traces}
        rows: List[Tuple[Any, ...]]
        if q.startswith("SELECT t.id, t.id, t.app_id, t.created_at"):
            rows = [(t["id"], t["id"], t["app_id"], t["created_at"]) for t in self.traces]
        elif q.startswith("SELECT f.trace_id"):
            return []                      # the sample records no frozen reproductions
        elif q.startswith("SELECT v.id, v.trace_id, v.verdict, v.created_at"):
            n = _marks(q, "v.verdict IN (")
            verdicts = set(rest[:n])
            rest = rest[n:]
            rows = [(v["id"], v["trace_id"], v["verdict"], v["created_at"],
                     app_of.get(v["trace_id"])) for v in self.verifications
                    if v["verdict"] in verdicts]
        else:                              # the links source
            # Its last column: the trace's earliest verification with one of the verdicts
            # the select's own list names (the confirmed ones).
            n = _marks(q, "v.verdict IN (")
            verdicts = set(rest[:n])
            rest = rest[n:]
            proven: Dict[str, Any] = {}
            for v in self.verifications:
                t = v["trace_id"]
                if v["verdict"] in verdicts and (
                        t not in proven or _when(v["created_at"]) < _when(proven[t])):
                    proven[t] = v["created_at"]
            # Then the trace's fingerprint: the failure the claim is judged by.
            rows = [(lk["id"], lk["trace_id"], lk["status"], lk["updated_at"],
                     app_of.get(lk["trace_id"]), proven.get(lk["trace_id"]),
                     (self._by_id.get(lk["trace_id"]) or {}).get("fingerprint"))
                    for lk in self.links]
        if "created_at >= ?" in q or "updated_at >= ?" in q:
            bound = _when(rest.pop(0))
            rows = [r for r in rows if _when(r[3]) >= bound]
        if "created_at <= ?" in q or "updated_at <= ?" in q:
            ceiling = _when(rest.pop(0))
            rows = [r for r in rows if _when(r[3]) <= ceiling]
        limit, offset = int(rest[-2]), int(rest[-1])
        rows.sort(key=lambda r: (_when(r[3]), r[0]))
        return rows[offset:offset + limit]

    def _new_reads(self, q: str, params: Tuple) -> Optional[List[Tuple]]:
        """The reads the role pages added (links, events, app names, leadership aggregates).
        ``None`` means the query is not one of them."""
        if q.startswith(("SELECT t.id, t.id, t.app_id", "SELECT f.trace_id, f.trace_id",
                         "SELECT v.id, v.trace_id, v.verdict, v.created_at",
                         "SELECT l.id, l.trace_id, l.status, l.updated_at")):
            return self._event_rows(q, params)
        if q.startswith("SELECT DISTINCT app_id FROM stepstitch_traces"):
            return [(a,) for a in sorted({t["app_id"] for t in self.traces if t["app_id"]})]
        if q.startswith("SELECT id, trace_id, kind, label, url, status, created_by, "
                        "created_at, updated_at FROM stepstitch_trace_links WHERE trace_id = ?"):
            mine = sorted((lk for lk in self.links if lk["trace_id"] == params[0]),
                          key=lambda lk: (_when(lk["created_at"]), lk["id"]), reverse=True)
            return [self._link_tuple(lk) for lk in mine]
        if q.startswith("SELECT updated_at FROM stepstitch_trace_links WHERE trace_id = ?"):
            return [(lk["updated_at"],) for lk in self.links if lk["trace_id"] == params[0]]
        if q.startswith("SELECT trace_metadata FROM stepstitch_traces ORDER BY created_at DESC"):
            limit = int(q.rsplit("LIMIT", 1)[1])
            return [(t["trace_metadata"],) for t in self._traces_desc[:limit]]
        # --- leadership: three aggregates over the whole store, grouped here ---
        if q.startswith("SELECT fingerprint, app_id, MIN(created_at), MAX(created_at), COUNT(*)"):
            groups: Dict[Tuple, List[Dict[str, Any]]] = {}
            for t in self.traces:
                if t["fingerprint"]:
                    groups.setdefault((t["fingerprint"], t["app_id"]), []).append(t)
            return [(fp, app, min((t["created_at"] for t in ts), key=_when),
                     max((t["created_at"] for t in ts), key=_when), len(ts))
                    for (fp, app), ts in groups.items()]
        if q.startswith("SELECT fingerprint, MIN(created_at) FROM stepstitch_verifications"):
            first: Dict[str, Any] = {}
            for v in self.verifications:
                if v["verdict"] == params[0] and v.get("fingerprint") is not None:
                    fp = v["fingerprint"]
                    if fp not in first or _when(v["created_at"]) < _when(first[fp]):
                        first[fp] = v["created_at"]
            return list(first.items())
        if q.startswith("SELECT t.fingerprint, MIN(v.created_at) FROM stepstitch_verifications"):
            # Every confirmed proof, through its trace's fingerprint (proof.first_proofs).
            first = {}
            for v in self.verifications:
                trace = self._by_id.get(v["trace_id"])
                if v["verdict"] == params[0] and trace and trace["fingerprint"]:
                    fp = trace["fingerprint"]
                    if fp not in first or _when(v["created_at"]) < _when(first[fp]):
                        first[fp] = v["created_at"]
            return list(first.items())
        if q.startswith("SELECT MIN(created_at) FROM stepstitch_traces"):
            return [(min((t["created_at"] for t in self.traces), key=_when, default=None),)]
        if q.startswith("SELECT DISTINCT t.fingerprint FROM stepstitch_trace_links l"):
            return [(fp,) for fp in dict.fromkeys(
                self._by_id[lk["trace_id"]]["fingerprint"] for lk in self.links
                if lk["status"] == params[0] and lk["trace_id"] in self._by_id
                and self._by_id[lk["trace_id"]]["fingerprint"])]
        # --- per-trace aggregates behind the shape annotations ---
        if q.startswith("SELECT trace_id, MIN(created_at) FROM stepstitch_verifications"):
            ids = set(params[1:])
            first = {}
            for v in self.verifications:
                if v["verdict"] == params[0] and v["trace_id"] in ids:
                    t = v["trace_id"]
                    if t not in first or _when(v["created_at"]) < _when(first[t]):
                        first[t] = v["created_at"]
            return list(first.items())
        if q.startswith("SELECT trace_id, MAX(frozen_at) FROM stepstitch_frozen_repros"):
            return []                      # the sample records no frozen reproductions
        if q.startswith("SELECT trace_id, MAX(created_at) FROM stepstitch_verifications "
                        "WHERE verdict IN ("):
            n = _marks(q, "verdict IN (")
            verdicts, ids = set(params[:n]), set(params[n:])
            last: Dict[str, Any] = {}
            for v in self.verifications:
                if v["verdict"] in verdicts and v["trace_id"] in ids:
                    t = v["trace_id"]
                    if t not in last or _when(v["created_at"]) > _when(last[t]):
                        last[t] = v["created_at"]
            return list(last.items())
        if q.startswith("SELECT trace_id, kind, label, url, status, updated_at "
                        "FROM stepstitch_trace_links WHERE trace_id IN"):
            ids = set(params)
            return [(lk["trace_id"], lk["kind"], lk["label"], lk["url"], lk["status"],
                     lk["updated_at"]) for lk in self.links if lk["trace_id"] in ids]
        return None

    async def fetchall(self, query: str, params: Tuple = ()) -> List[Tuple]:
        q = " ".join(query.split())

        if q.startswith("SELECT id, app_id, project_id, user_id, explanation, created_at"):
            limit = int(params[-1]) if params else 50
            return [(t["id"], t["app_id"], t["project_id"], t["user_id"],
                     t["explanation"], t["created_at"]) for t in self._traces_desc[:limit]]

        if q.startswith("SELECT id, action, actor, detail, created_at"):
            return self._audit_page(q, params)

        extra = self._new_reads(q, params)
        if extra is not None:
            return extra

        if q.startswith("SELECT id, fingerprint, created_at, app_id FROM stepstitch_traces"):
            limit = int(params[0]) if params else 500
            return [(t["id"], t["fingerprint"], t["created_at"], t["app_id"])
                    for t in self._traces_desc if t["fingerprint"]][:limit]

        if q.startswith("SELECT trace_id, fix_ref, run_url, fingerprint, evidence_grade "
                        "FROM stepstitch_verifications"):
            want = params[0] if params else None
            grades = set(params[1:3])
            return [
                (v["trace_id"], v["fix_ref"], v["run_url"], v["fingerprint"],
                 v.get("evidence_grade", ASSERTED))
                for v in self._verifs_desc
                if v["verdict"] == want and v.get("fingerprint") is not None
                and v.get("evidence_grade", ASSERTED) in grades
            ]
        # The "Needs you" annotations (router._annotate_for_needs_you): when each fix was
        # proven (so the header counts the recorded fix against the pinned clock), which
        # hidden checks failed, and the footsteps readiness is judged from.
        if q.startswith("SELECT trace_id, created_at FROM stepstitch_verifications "
                        "WHERE verdict = ?"):
            want, limit = params[0], int(params[1])
            return [(v["trace_id"], v["created_at"]) for v in self._verifs_desc
                    if v["verdict"] == want][:limit]
        if q.startswith("SELECT trace_id FROM stepstitch_verifications "
                        "WHERE held_out_result = ?"):
            # Uncapped: the router reads every failed hidden check (an optional LIMIT
            # is still honoured).
            want = params[0]
            failed = [(v["trace_id"],) for v in self._verifs_desc
                      if v.get("held_out_result") == want]
            return failed[:int(params[1])] if len(params) > 1 else failed
        if q.startswith("SELECT id, footsteps FROM stepstitch_traces WHERE id IN"):
            return [(i, self._by_id[i]["footsteps"]) for i in params if i in self._by_id]

        if q.startswith("SELECT verdict, created_at FROM stepstitch_verifications "
                        "WHERE trace_id = ?"):
            return [(v["verdict"], v["created_at"]) for v in self._verifs_desc
                    if v["trace_id"] == params[0]]

        if q.startswith("SELECT trace_id, verdict FROM stepstitch_verifications"):
            limit = int(params[0]) if params else 500
            return [(v["trace_id"], v["verdict"]) for v in self._verifs_desc[:limit]]

        if q.startswith("SELECT trace_id, fix_ref, run_url, fingerprint"):
            verdict, limit = params[0], int(params[1])
            return [(v["trace_id"], v["fix_ref"], v["run_url"], v["fingerprint"])
                    for v in self._verifs_desc
                    if v["verdict"] == verdict and v["fingerprint"]][:limit]

        if q.startswith("SELECT trace_id, pre_passed, post_passed, verdict, fix_ref, run_url"):
            if "WHERE trace_id = ?" in q:
                rows = [v for v in self._verifs_desc if v["trace_id"] == params[0]]
            else:  # the corpus: WHERE verdict = ? LIMIT ?
                rows = [v for v in self._verifs_desc if v["verdict"] == params[0]]
                rows = rows[:int(params[1])]
            return [(v["trace_id"], v["pre_passed"], v["post_passed"], v["verdict"],
                     v["fix_ref"], v["run_url"], v["created_at"]) for v in rows]

        return self._miss(q, [])


def render_dashboard(nonce: str, *, demo: bool) -> str:
    """The one console template, in operator mode or public-demo mode."""
    # The API base is derived in the browser from the page's own path, so this template
    # works unchanged at "/dashboard", "/demo/dashboard", or behind a site proxy.
    return (
        DASHBOARD_HTML
        .replace("__CSP_NONCE__", nonce)
        .replace("__FONT_SANS_B64__", GEIST_SANS_WOFF2_B64)
        .replace("__DEMO_MODE__", "true" if demo else "false")
    )


def dashboard_csp(nonce: str) -> str:
    return (
        "default-src 'none'; "
        f"script-src 'nonce-{nonce}'; "
        "style-src 'unsafe-inline'; "
        "connect-src 'self'; "
        "img-src 'self' data:; "
        "font-src data:; "
        "base-uri 'none'; "
        "frame-ancestors 'none'; "
        "form-action 'none'"
    )


def build_demo_app(dataset: Optional[Dict[str, Any]] = None, *,
                   strict: bool = False) -> FastAPI:
    """A credential-free, read-only copy of the console over synthetic data."""
    import secrets

    dataset = dataset if dataset is not None else load_dataset()
    store = _ReadOnlyStore(dataset, strict=strict)
    # The overview windows its chart on "today". The sample was recorded at a fixed moment,
    # so the demo's clock is that moment; otherwise the window drifts past the data and the
    # chart goes empty. A dataset without "now" falls back to the real clock.
    pinned = dataset.get("now")

    def _clock() -> datetime:
        if not pinned:
            return datetime.now(timezone.utc)
        moment = datetime.fromisoformat(pinned)
        return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    profile = load_profile("financial-services-enterprise")

    async def _no_audit(action: str, actor: str, detail: dict) -> None:
        return None  # the demo's audit trail is part of the dataset, not written at runtime

    async def _repro_config() -> ReproConfig:
        return ReproConfig.from_dict({
            "base_url": DEMO_BASE_URL,
            "route_params": {"id": "1001"},
            "auth": {"fixture": "tests/auth.setup.ts", "env_vars": ["E2E_USER_EMAIL"]},
        })

    router = create_stepstitch_router(
        # No credential is required or accepted: the demo has nothing worth gating.
        get_user_id=lambda: "demo",
        require_admin=lambda: {"user_id": "demo"},
        execute=store.execute,
        fetchone=store.fetchone,
        fetchall=store.fetchall,
        audit=_no_audit,
        generate_playwright_test=generate_playwright_test,
        base_url=DEMO_BASE_URL,
        scrub_policy=profile,
        repro_config_provider=_repro_config,
        clock=_clock,
    )

    app = FastAPI(title="StepStitch demo console", docs_url=None, redoc_url=None)
    app.state.store = store  # a test seam: what the sample could not answer
    app.include_router(router, prefix="/api")

    @app.middleware("http")
    async def _read_only(request, call_next):
        # Defence in depth. The store cannot write, but a demo that merely *looks* immutable
        # is not the same as one that refuses.
        if request.method not in ("GET", "HEAD"):
            if not _is_preview_post(request.method, request.url.path):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "the demo console is read-only"},
                )
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response

    @app.get("/dashboard")
    async def demo_dashboard() -> HTMLResponse:
        nonce = secrets.token_urlsafe(16)
        return HTMLResponse(content=render_dashboard(nonce, demo=True),
                            headers={"Content-Security-Policy": dashboard_csp(nonce)})

    # Demo twins of the admin reads the console makes. Read-only, fixture-backed.
    @app.get("/admin/status")
    async def demo_status() -> dict:
        return {
            "status": "ok", "profile": profile.name, "retention_days": 30,
            "traces": len(store.traces), "audit_events": len(store.audit),
            "agents_total": 2, "agents_active": 2,
            "verifications": len(store.verifications),
            "base_url_configured": True, "repro_config_ready": True,
            "demo": True,
        }

    @app.get("/admin/config/scrub")
    async def demo_scrub_config() -> dict:
        return {"status": "ok", "base_profile": profile.name,
                "extra_redactions": [], "extra_forbidden_keys": []}

    @app.get("/admin/config/repro")
    async def demo_repro_config() -> dict:
        cfg = await _repro_config()
        return {"status": "ok", "config": cfg.as_dict(), "env_base_url": DEMO_BASE_URL,
                "default_base_url": DEMO_BASE_URL, "readiness": []}

    @app.get("/admin/session/{trace_id}/execution")
    async def demo_execution(trace_id: str) -> dict:
        # The same projection the real host serves (execution_summary over the
        # trace's readiness + verification rows), so the console's unified
        # status header renders — and stays honest — in the demo too.
        trace = next((t for t in store.traces if t["id"] == trace_id), None)
        if trace is None:
            raise HTTPException(status_code=404, detail="Trace not found")
        cfg = await _repro_config()
        footsteps = json.loads(trace["footsteps"])
        rows = [v for v in store.verifications if v.get("trace_id") == trace_id]
        summary = execution_summary(
            readiness(cfg, footsteps, fallback_base_url=DEMO_BASE_URL),
            verifications=rows,
        )
        # The same additive referee fields the real host serves, read from the recorded
        # example. A row without the numbers gives None ("not run yet"), never zeros.
        fixed = next((v for v in rows if v.get("verdict") == "confirmed_fixed"), None)
        referee = None
        if (fixed and isinstance(fixed.get("red_runs"), int)
                and isinstance(fixed.get("red_failures"), int)):
            referee = {"red_runs": fixed["red_runs"], "red_failures": fixed["red_failures"],
                       "held_out_check": ("armed"
                                          if fixed.get("held_out_red_verdict") == "reproduced"
                                          else "not_applicable"),
                       # A confirmed fix needs a measured red, so the recorded one is it.
                       "red_verdict": "reproduced"}
        latest_fix = ({"verdict": "confirmed_fixed", "fixed_commit": fixed.get("fixed_commit"),
                       "runs": fixed.get("runs"), "runs_passed": fixed.get("runs_passed"),
                       "held_out_result": fixed.get("held_out_result"),
                       "created_at": fixed.get("created_at")} if fixed else None)
        # The recorded verdicts, newest first, in the real host's shape (the console reads
        # them to tell a failed fix from one never tried).
        verifications = [
            {"pre_passed": v.get("pre_passed"), "post_passed": v.get("post_passed"),
             "verdict": v.get("verdict"), "evidence_grade": v.get("evidence_grade"),
             "created_at": v.get("created_at")}
            for v in sorted(rows, key=lambda v: str(v.get("created_at")), reverse=True)]
        return {"status": "ok", "trace_id": trace_id, "demo": True,
                "profile": profile.name, "customer_data_status": "not_verified",
                "referee": referee, "latest_fix": latest_fix,
                "verifications": verifications,
                **summary}

    @app.get("/admin/posture")
    async def demo_posture() -> dict:
        # The host's own posture code over the sample's rows: only what the store can back is
        # present. The sample was recorded at its pinned moment, so the seven-day window is
        # measured from there. Refusals are counted only if the dataset holds refusal rows;
        # there is no purge job to report an interval for.
        has_refusals = any(a["action"] == "stepstitch.scrub_reject" for a in store.audit)
        facts = await build_posture(
            fetchone=store.fetchone, fetchall=store.fetchall, profile=profile.name,
            retention_days=30, now=_clock(), count_scrub_refusals=has_refusals)
        return {**facts, "demo": True}

    @app.get("/admin/config/apps")
    async def demo_app_labels() -> dict:
        # The recorded app names, validated by the same class the real host reads them with.
        labels = AppLabels.from_dict(store.app_labels)
        seen = sorted({t["app_id"] for t in store.traces if t["app_id"]})
        return {"status": "ok", **labels.as_dict(), "seen": seen, "demo": True}

    @app.get("/admin/agents")
    async def demo_agents() -> dict:
        # Illustrative only — no token exists for any of these, and none can be issued.
        # Same keys as the real host, ``last_used`` included: the CI token's is the moment
        # it posted the sample's newest proof.
        return {"status": "ok", "agents": [
            {"id": "agt_demo_assistant", "name": "Coding assistant (read-only)",
             "scope": "repros", "revoked": False,
             "created_at": "2026-07-14T10:00:00+00:00", "created_by": "demo",
             "last_used": "2026-07-20T11:30:00+00:00"},
            {"id": "agt_demo_ci", "name": "CI verification", "scope": "verify",
             "revoked": False,
             "created_at": "2026-07-14T10:05:00+00:00", "created_by": "demo",
             "last_used": "2026-07-20T10:24:00+00:00"},
        ]}

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok", "demo": True}

    return app
