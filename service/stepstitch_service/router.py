"""StepStitch ingestion + operator router (decoupled factory).

The package never imports a host application. The host calls
``create_stepstitch_router(...)`` and injects its own auth dependencies and async DB
callables. DB callables use ``?`` placeholders (the host adapts to its driver).

Contract: see contracts/stepstitch.md. Write = any authed user (bound to caller).
Operator reads = admin only, and every read emits an audit event.
"""
from __future__ import annotations

import base64
import hashlib
import inspect
import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Literal, Optional, Tuple

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool

from .agent_packet import (
    NEVER_FROM_PRODUCTION,
    NEVER_FROM_REPORTED_SESSION,
)
from .agent_packet import build_packet as build_agent_packet
from .app_labels import AppLabels
from .attestation import (
    build_attestation,
    bundle_sha256,
    canonical_bytes,
    verify_recipe,
)
from .blockers import explain as explain_blocker
from .delivery.base import DeliveryError, DeliveryService, RecordWriter
from .egress import guard_outbound
from .events import CLAIMED_STATUS, DEFAULT_LIMIT, MAX_LIMIT, CursorError, read_events
from .evidence import ASSERTED, GRADE_MEANING, MEASURED, SIGNED, TamperError, derive_grade
from .evidence import verify_bundle as verify_evidence_bundle
from .fix_memory import fingerprint as fix_fingerprint
from .fix_memory import match as fix_match
from .fragility import compute_fragility_map, minimal_repro
from .github_bridge.content import branch_name, regression_test_path
from .integrations.base import DraftAdapter, build_trace_summary, export_preview
from .links import LinkError, validate_link
from .metrics import PROOF_FAILED_ORDER, parse_time
from .metrics import headline as overview_headline
from .metrics import leadership as overview_leadership
from .metrics import needs_you as overview_needs_you
from .metrics import summary as overview_summary
from .proof import failure_key, first_proofs
from .replayability import score_trace
from .report_status import newest as newest_timestamp
from .report_status import report_status
from .repro_config import readiness
from .retention import delete_orphaned_links, purge_expired_traces
from .scrubber import (
    FINANCIAL_SERVICES_ENTERPRISE,
    IDENTIFIER_PATTERN,
    ScrubPolicy,
    ScrubRejection,
    scrub_trace_payload,
)
from .shapes import STAGE_ORDER
from .shapes import board as shape_board
from .shapes import cluster as cluster_shapes
from .verification.verdict import (
    ALL_VERDICTS,
    VERDICT_CONFIRMED_FIXED,
    derive_verdict,
    referee_verdict,
)

logger = logging.getLogger("stepstitch")

# Injected callable signatures.
ExecuteFn = Callable[..., Awaitable[None]]
FetchOneFn = Callable[..., Awaitable[Optional[Any]]]
FetchAllFn = Callable[..., Awaitable[List[Any]]]
AuditFn = Callable[[str, str, Dict[str, Any]], Awaitable[None]]
# Org-wide kill switch. Returns truthy when capture is allowed. May be sync or async.
CaptureEnabledFn = Callable[[], Any]


# Field caps on a report. The ingest token is public, so the schema — not the SDK — bounds
# how much one report can make the server store and scrub. Each is generous next to a real
# report (the SDK buffers 50 footsteps; the scrubber keeps 280 characters of free text) and
# small next to a flood. The byte cap and rate limits live in ``ingest_limits.py``.
MAX_FOOTSTEPS = 500
MAX_ROUTE_LEN = 2048
MAX_SELECTOR_LEN = 1024
MAX_LABEL_LEN = 1024
MAX_TIMESTAMP_LEN = 64
MAX_EXPLANATION_LEN = 10_000
MAX_METADATA_KEYS = 64


class FootstepSchema(BaseModel):
    # extra="forbid": an unknown key on a footstep (screenshot, value, html, ...) is
    # refused with 422 at the door. Without this, pydantic silently discards unknown
    # keys — they never reach the scrubber, so they could never be rejected or even
    # counted, and a hostile client's probe would look like a clean ingest.
    model_config = ConfigDict(extra="forbid")

    timestamp: str = Field(max_length=MAX_TIMESTAMP_LEN)
    # Spelled out rather than built from replayability.SUPPORTED_STEP_TYPES because mypy
    # needs Literal args at type-check time; the parity test in test_compiler.py is what
    # keeps this, the tuple, and the SDK's TypeScript union from drifting apart. A type
    # outside this set is refused with 422 at the door — the compiler would silently skip
    # it, the scorer would once have graded the wreckage A, and a hand-typed `navigate`
    # did exactly that live.
    type: Literal["navigation", "click", "input", "api_error", "exception"]
    route: str = Field(max_length=MAX_ROUTE_LEN)
    target: Optional[str] = Field(default=None, max_length=MAX_SELECTOR_LEN)
    label: str = Field(default="[masked]", max_length=MAX_LABEL_LEN)
    metadata: Optional[Dict[str, Any]] = None

    @field_validator("metadata")
    @classmethod
    def _bounded_step_metadata(cls, value: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if value is not None and len(value) > MAX_METADATA_KEYS:
            raise ValueError(f"footstep metadata may carry at most {MAX_METADATA_KEYS} keys")
        return value


class IngestTracePayload(BaseModel):
    # Same boundary as FootstepSchema: a hostile top-level key ({"cookies": ...})
    # must 422, not vanish before the scrubber can see it.
    model_config = ConfigDict(extra="forbid")

    # Neutral default for hand-rolled clients that omit it; the SDK always sets its own.
    app_id: str = Field(default="unknown", pattern=IDENTIFIER_PATTERN)
    project_id: Optional[str] = Field(default=None, pattern=IDENTIFIER_PATTERN)
    explanation: Optional[str] = Field(default=None, max_length=MAX_EXPLANATION_LEN)
    footsteps: List[FootstepSchema] = Field(max_length=MAX_FOOTSTEPS)
    consent_version: Optional[str] = Field(default=None, pattern=IDENTIFIER_PATTERN)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("metadata")
    @classmethod
    def _bounded_metadata(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        if len(value) > MAX_METADATA_KEYS:
            raise ValueError(f"metadata may carry at most {MAX_METADATA_KEYS} keys")
        return value


class DeliverPayload(BaseModel):
    # Governance: a write requires a named human approver and an idempotency key.
    approved_by: str
    idempotency_key: str
    targets: Optional[List[str]] = None


class GitHubIssuePayload(BaseModel):
    approved_by: str


class GitHubPrPayload(BaseModel):
    approved_by: str
    idempotency_key: str


class AttestationCheck(BaseModel):
    """A bundle handed back for checking. ``bundle`` may be the whole issued document, or
    just the payload with the hash and signature supplied alongside it."""

    bundle: dict = {}
    bundle_sha256: Optional[str] = None
    signature: Optional[str] = None


class VerifyPayload(BaseModel):
    pre_passed: bool
    post_passed: Optional[bool] = None
    fix_ref: Optional[str] = None
    run_url: Optional[str] = None
    # FixProof bindings: WHICH code the two measurements are about. Optional — a caller
    # that has no repository can still report — but never coerced: a value that is not a
    # full 40-hex commit id is refused, because a proof subject built from "main" or an
    # abbreviated SHA would name nothing verifiable.
    base_commit: Optional[str] = None
    fixed_commit: Optional[str] = None
    # The CI referee (verification/verdict.py::referee_verdict). Optional so an older
    # workflow still gets a 200 — but without all three a red->green is recorded as
    # unverified_template, never confirmed_fixed.
    #   script_sha256       sha256 of the spec CI actually ran (it checked it against the
    #                       X-StepStitch-Script-SHA256 header of GET /playwright)
    #   changed_test_paths  test / test-config / CI files the fix changed (git diff base...fix)
    #   template_version    the generated workflow's version (github_bridge/workflow.py)
    script_sha256: Optional[str] = None
    changed_test_paths: Optional[List[str]] = Field(default=None, max_length=1000)
    template_version: Optional[int] = Field(default=None, ge=1, le=10_000)

    @field_validator("script_sha256")
    @classmethod
    def _sha256_hex(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        v = v.strip().lower()
        if v.startswith("sha256:"):
            v = v[len("sha256:"):]
        if not v:
            return None
        if not re.fullmatch(r"[0-9a-f]{64}", v):
            raise ValueError("script_sha256 must be a 64-hex sha256 digest")
        return v

    @field_validator("changed_test_paths")
    @classmethod
    def _bounded_paths(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        # Repository-relative paths, reported by CI. Bounded so a report cannot become an
        # arbitrary blob; empty entries (a trailing newline in a shell list) are dropped.
        if v is None:
            return v
        out = []
        for p in v:
            if len(p) > 1024:
                raise ValueError("changed_test_paths entries must be at most 1024 chars")
            p = p.strip()
            if p:
                out.append(p)
        return out

    @field_validator("run_url")
    @classmethod
    def _http_url_only(cls, v: Optional[str]) -> Optional[str]:
        # run_url is rendered as a link in the operator dashboard; only http(s) is
        # storable so a javascript:/data: scheme can never reach the DOM (trust boundary B2).
        if v is None:
            return v
        v = v.strip()
        if not v:
            return None
        if not re.match(r"^https?://", v, re.IGNORECASE):
            raise ValueError("run_url must be an http(s) URL")
        return v

    @field_validator("base_commit", "fixed_commit")
    @classmethod
    def _full_commit_or_nothing(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        v = v.strip().lower()
        if not v:
            return None
        if not re.fullmatch(r"[0-9a-f]{40}", v):
            raise ValueError("commit must be a full 40-hex git commit id")
        return v


# GET /session/{id}/playwright pins the spec it serves with this header (see post_verify).
SCRIPT_SHA256_HEADER = "X-StepStitch-Script-SHA256"


def _script_sha256(code: str) -> str:
    """sha256 of a compiled spec's exact bytes as served and as CI writes it (UTF-8)."""
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def _encode_audit_cursor(created_at: Any, row_id: Any) -> str:
    stamp = created_at.isoformat() if hasattr(created_at, "isoformat") else str(created_at)
    raw = json.dumps([stamp, str(row_id)], separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_audit_cursor(cursor: str) -> Tuple[datetime, str]:
    """The (created_at, id) a cursor names, or a plain 400. Opaque to callers."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        stamp, row_id = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
        when = datetime.fromisoformat(stamp)
        if when.tzinfo is None or not isinstance(row_id, str):
            raise ValueError("cursor")
        return when, row_id
    except (ValueError, TypeError, UnicodeError):
        raise HTTPException(status_code=400, detail="invalid cursor")


def _actor_id(actor: Any) -> str:
    if isinstance(actor, dict):
        return str(actor.get("user_id") or actor.get("id") or actor.get("sub") or "unknown")
    return str(actor)


def _is_agent(actor: Any) -> bool:
    """True when the caller is a registered agent token (the host stamps ``agent_id``)."""
    return isinstance(actor, dict) and bool(actor.get("agent_id"))


def is_older_schema(exc: BaseException) -> bool:
    """True when a read failed only because the store predates a column or table.

    SQLite says "no such column/table"; Postgres raises SQLSTATE 42703 (undefined column)
    or 42P01 (undefined table), worded "... does not exist". Anything else is a real
    error and must surface, not be read as "nothing recorded".
    """
    code = getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)
    if code in ("42703", "42P01"):
        return True
    text = str(exc).lower()
    return ("no such column" in text or "no such table" in text
            or ("does not exist" in text and ("column" in text or "relation" in text)))


def _soft(dep: Callable[..., Any]) -> Callable[..., Any]:
    """``dep`` with the same parameters, but a refusal (401 or 403) comes back as ``(False, None)``
    instead of an error, so one route can try two credentials in turn. Only a 401 or 403
    counts as a refusal; any other failure (a 503 or 429 from a host's identity provider
    included) still surfaces."""
    sig = inspect.signature(dep, eval_str=True)

    async def attempt(**kwargs: Any) -> Any:
        try:
            if inspect.iscoroutinefunction(dep):
                result = await dep(**kwargs)
            else:
                result = await run_in_threadpool(dep, **kwargs)
                if inspect.isawaitable(result):
                    result = await result
        except HTTPException as exc:
            if exc.status_code not in (401, 403):
                raise     # an identity provider that is down is not a refusal
            return (False, None)
        return (True, result)

    attempt.__signature__ = sig  # type: ignore[attr-defined]
    return attempt


def _loads(value: Any) -> Any:
    return json.loads(value) if isinstance(value, (str, bytes)) else value


def _safe_filename(trace_id: str, suffix: str) -> str:
    """A download filename that cannot smuggle a path or a header break out of a trace id."""
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", trace_id)[:64] or "trace"
    return f"stepstitch-{stem}{suffix}"


def create_stepstitch_router(
    *,
    get_user_id: Callable[..., Any],
    require_admin: Callable[..., Any],
    require_destructive: Optional[Callable[..., Any]] = None,
    execute: ExecuteFn,
    fetchone: FetchOneFn,
    fetchall: FetchAllFn,
    audit: Optional[AuditFn] = None,
    generate_playwright_test: Callable[..., str],
    base_url: str = "http://localhost:3000",
    retention_days: int = 30,
    capture_enabled: Optional[CaptureEnabledFn] = None,
    scrub_policy: ScrubPolicy = FINANCIAL_SERVICES_ENTERPRISE,
    scrub_policy_provider: Optional[Callable[[], Any]] = None,
    repro_config_provider: Optional[Callable[[], Any]] = None,
    sign_blob: Optional[Callable[[bytes], Any]] = None,
    draft_adapters: Optional[List[DraftAdapter]] = None,
    record_writers: Optional[List[RecordWriter]] = None,
    github_bridge: Optional[Any] = None,
    clock: Optional[Callable[[], datetime]] = None,
) -> APIRouter:
    """Build the StepStitch router with host-injected auth + DB.

    ``get_user_id`` / ``require_admin`` are FastAPI dependency callables. ``execute`` /
    ``fetchone`` / ``fetchall`` are async DB functions using ``?`` placeholders.
    ``generate_playwright_test`` is the deterministic compiler.

    ``capture_enabled`` is the org-wide **kill switch** (Reg S-P incident-response, see
    INCIDENT-RESPONSE.md). When supplied and it returns falsy, ingestion is refused
    with 503 — the first action in an IR runbook, halting capture tenant-wide without a
    redeploy. Reads/deletes/purge stay available so operators can still respond.

    ``scrub_policy`` is the server-side **trust boundary** (see scrubber.py). Every
    payload is scrubbed before storage, independent of the SDK, so a hand-rolled or
    hostile POST cannot persist NPI (SSNs, account numbers, raw URLs, request/response
    bodies, unexpected metadata). The default is the strict financial-services posture.

    ``draft_adapters`` are the system-of-record exporters (the built-in pack — see
    ``integrations.bundle.default_draft_adapters``). The core never imports concrete
    adapters; a host injects them (a layering rule). When none are supplied, the
    export-preview endpoints return an empty draft set (the core still serves all read-only
    operations).

    ``record_writers`` enable the OPTIONAL governed direct-write (``delivery/``). Off unless
    the host injects configured writers (which carry the system-of-record credentials in a
    closure — core stores none). When enabled, ``POST /session/{id}/deliver`` requires a
    named human approver + idempotency key, defaults to a dry run, and sends only the
    sanitized export-preview draft. It is intentionally NOT part of the MCP/Copilot agent
    surface. When no writers are injected, ``/deliver`` returns 404.
    """
    router = APIRouter(prefix="/stepstitch/v1", tags=["StepStitch"])
    adapters: List[DraftAdapter] = list(draft_adapters or [])
    # Optional governed direct-write. Disabled unless the host injects writers.
    delivery = DeliveryService(record_writers)
    # Destructive ops (deliver / delete-by-user / purge) may require a stricter gate than
    # the read surface (least privilege). A host injects require_destructive — e.g. an
    # admin-role check — and it falls back to require_admin (unchanged single-tier behavior).
    require_destructive = require_destructive or require_admin

    async def _audit(action: str, actor_id: str, detail: Dict[str, Any]) -> None:
        if audit is not None:
            try:
                await audit(action, actor_id, detail)
            except Exception:  # never let audit failure mask the request
                logger.exception("stepstitch audit failed action=%s", action)

    async def _repro_config() -> Any:
        """The project's reproduction settings, re-read per request so an operator's change
        applies without a restart. A provider failure falls back to defaults — the compiler
        degrades to a NEEDS-CONFIG checklist rather than failing to produce a test."""
        if repro_config_provider is None:
            return None
        try:
            result = repro_config_provider()
            if inspect.isawaitable(result):
                result = await result
            return result
        except Exception:
            logger.exception("stepstitch repro config unavailable; using defaults")
            return None

    async def _compile(trace_id: str, footsteps: List[Dict[str, Any]]) -> str:
        """Every compiled reproduction goes through here so project config is never skipped."""
        cfg = await _repro_config()
        return generate_playwright_test(trace_id, footsteps, base_url, config=cfg)

    async def _capture_allowed() -> bool:
        if capture_enabled is None:
            return True
        try:
            result = capture_enabled()
            if inspect.isawaitable(result):
                result = await result
            return bool(result)
        except Exception:  # a broken flag must fail safe → capture OFF
            logger.exception("stepstitch capture_enabled check failed; refusing capture")
            return False

    @router.post("/session")
    async def save_session_trace(
        payload: IngestTracePayload,
        user_id: str = Depends(get_user_id),
    ) -> Dict[str, Any]:
        if not await _capture_allowed():
            raise HTTPException(status_code=503, detail="StepStitch capture is disabled")

        # Server-side trust boundary: scrub BEFORE anything touches storage. The SDK
        # redacts in the browser, but the server never trusts the client.
        raw = {
            "explanation": payload.explanation,
            "footsteps": [f.model_dump() for f in payload.footsteps],
            "metadata": dict(payload.metadata),
        }
        # Resolve the active policy per-ingest: the base profile, optionally TIGHTENED by
        # operator overrides (dashboard scrub editor). A broken provider falls back to the
        # base policy so the trust boundary never weakens or fails open.
        policy = scrub_policy
        if scrub_policy_provider is not None:
            try:
                policy = await scrub_policy_provider()
            except Exception:
                logger.exception("stepstitch scrub_policy_provider failed; using base policy")
                policy = scrub_policy
        try:
            scrubbed, scrub_report = scrub_trace_payload(raw, policy)
        except ScrubRejection as exc:
            await _audit("stepstitch.scrub_reject", str(user_id),
                         {"fields": exc.fields, "policy": policy.name})
            raise HTTPException(
                status_code=422,
                detail={"error": "payload rejected by scrub policy", "fields": exc.fields},
            ) from exc

        if scrub_report["scrub_status"] != "clean":
            logger.info(
                "stepstitch scrubbed fields=%s policy=%s",
                scrub_report["scrubbed_fields"], scrub_report["policy"],
            )

        trace_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        expires = now + timedelta(days=retention_days)
        # Persist the scrub report alongside structural metadata so an operator (and a
        # compliance reviewer) can see exactly what the server stripped at ingestion.
        stored_metadata = dict(scrubbed["metadata"])
        stored_metadata["_scrub"] = scrub_report
        # Failure Shapes: compute the structural fingerprint at ingest so the console can cluster
        # with a query rather than parsing every footsteps blob per board load. Derived purely
        # from post-scrub structural fields (templated routes, structural selectors) — no NPI —
        # and stored outside the body so the shape survives retention purge.
        ingest_summary = build_trace_summary(
            trace_id, scrubbed["footsteps"], project_id=payload.project_id)
        fp_json = json.dumps(
            fix_fingerprint(ingest_summary.as_dict(), scrubbed["footsteps"]))
        await execute(
            "INSERT INTO stepstitch_traces (id, app_id, project_id, user_id, "
            "explanation, footsteps, trace_metadata, consent_version, "
            "retention_expires_at, created_at, fingerprint) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                trace_id,
                payload.app_id,
                payload.project_id,
                str(user_id),
                scrubbed["explanation"],
                json.dumps(scrubbed["footsteps"]),
                json.dumps(stored_metadata),
                payload.consent_version,
                expires,
                now,
                fp_json,
            ),
        )
        logger.info("stepstitch trace stored id=%s user=%s scrub=%s",
                    trace_id, user_id, scrub_report["scrub_status"])
        return {"status": "ok", "trace_id": trace_id, "scrub": scrub_report}

    @router.get("/sessions")
    async def list_sessions(
        admin: Any = Depends(require_admin),
        user_id: Optional[str] = Query(None),
        project_id: Optional[str] = Query(None),
        limit: int = Query(50, ge=1, le=200),
    ) -> Dict[str, Any]:
        agent_caller = _is_agent(admin)
        if agent_caller and user_id:
            # Filtering by end user would let an agent test whether a given person filed
            # a report — a membership oracle over the operator's customers.
            raise HTTPException(status_code=403,
                                detail="agents cannot filter sessions by end user")
        clauses: List[str] = []
        params: List[Any] = []
        if user_id:
            clauses.append("user_id = ?")
            params.append(user_id)
        if project_id:
            clauses.append("project_id = ?")
            params.append(project_id)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        rows = await fetchall(
            "SELECT id, app_id, project_id, user_id, explanation, created_at "
            f"FROM stepstitch_traces{where} ORDER BY created_at DESC LIMIT ?",
            tuple(params),
        )
        await _audit("stepstitch.list", _actor_id(admin),
                     {"user_id": user_id, "project_id": project_id})
        items = []
        for r in rows:
            item: Dict[str, Any] = {
                "trace_id": r[0],
                "app_id": r[1],
                "project_id": r[2],
                "created_at": r[5].isoformat() if hasattr(r[5], "isoformat") else r[5],
            }
            if agent_caller:
                # An agent is a third party to the customer: it learns that words exist,
                # never the words or whose they are.
                item["has_explanation"] = bool(r[4])
            else:
                item["user_id"] = r[3]
                item["explanation"] = r[4]
            items.append(item)
        return {"status": "ok", "sessions": items}

    @router.get("/audit")
    async def list_audit(
        admin: Any = Depends(require_admin),
        action: Optional[str] = Query(None),
        trace_id: Optional[str] = Query(None),
        limit: int = Query(100, ge=1, le=500),
        before: Optional[str] = Query(None, max_length=512),
    ) -> Dict[str, Any]:
        # Operator-only governance read of the durable audit trail. NOT an MCP/Copilot tool —
        # the audit log is for humans proving who/what accessed evidence, never for agents.
        # The detail column carries only structural ids (trace/correlation), never NPI.
        clauses: List[str] = []
        params: List[Any] = []
        if action:
            clauses.append("action = ?")
            params.append(action)
        if before:
            # Keyset paging on the strict pair (created_at, id), written out because a row
            # comparison is not portable to SQLite's older builds: rows sharing the cursor's
            # timestamp continue by id, so none is skipped or repeated at a page boundary.
            when, last_id = _decode_audit_cursor(before)
            clauses.append("(created_at < ? OR (created_at = ? AND id < ?))")
            params.extend([when, when, last_id])
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        # One extra row tells whether anything follows this page.
        params.append(limit + 1)
        rows = await fetchall(
            "SELECT id, action, actor, detail, created_at "
            f"FROM stepstitch_audit{where} ORDER BY created_at DESC, id DESC LIMIT ?",
            tuple(params),
        )
        next_cursor = None
        if len(rows) > limit:
            rows = rows[:limit]
            next_cursor = _encode_audit_cursor(rows[-1][4], rows[-1][0])
        entries = []
        for r in rows:
            detail = _loads(r[3]) if r[3] else None
            # Optional client-side-style filter by trace_id without a JSON query dependency.
            # It runs after the LIMIT, so a page can be short or empty while ``next`` is set;
            # following ``next`` still reaches every matching row.
            if trace_id and not (isinstance(detail, dict) and detail.get("trace_id") == trace_id):
                continue
            entries.append({
                "id": r[0],
                "action": r[1],
                "actor": r[2],
                "detail": detail,
                "created_at": r[4].isoformat() if hasattr(r[4], "isoformat") else r[4],
            })
        # Reading the audit log is itself an audited admin action.
        await _audit("stepstitch.audit_read", _actor_id(admin),
                     {"action_filter": action, "trace_id": trace_id, "returned": len(entries)})
        return {"status": "ok", "entries": entries, "next": next_cursor}

    @router.get("/session/{trace_id}")
    async def get_session(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        row = await fetchone(
            "SELECT footsteps, explanation, user_id, project_id, created_at "
            "FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        await _audit("stepstitch.read", _actor_id(admin), {"trace_id": trace_id})
        footsteps = _loads(row[0])
        return {
            "status": "ok",
            "trace_id": trace_id,
            "footsteps": footsteps,
            "explanation": row[1],
            "user_id": row[2],
            "project_id": row[3],
            "replayability": score_trace(footsteps),
        }

    @router.get("/session/{trace_id}/replayability")
    async def get_replayability(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        row = await fetchone(
            "SELECT footsteps FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        await _audit("stepstitch.replayability", _actor_id(admin), {"trace_id": trace_id})
        return {
            "status": "ok",
            "trace_id": trace_id,
            "replayability": score_trace(_loads(row[0])),
        }

    # --- Copilot-safe surface (read-only / draft; no delete, no SoR writes) ----

    @router.get("/session/{trace_id}/summary")
    async def get_summary(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        row = await fetchone(
            "SELECT footsteps, project_id FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        await _audit("stepstitch.summary", _actor_id(admin), {"trace_id": trace_id})
        summary = build_trace_summary(trace_id, _loads(row[0]), project_id=row[1])
        return {"status": "ok", "summary": summary.as_dict()}

    @router.get("/correlation/{correlation_id}/summary")
    async def get_summary_by_correlation(
        correlation_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        # Reverse lookup: a real ServiceNow incident / Salesforce case carries
        # correlation_id = "stepstitch:<trace_id>", so an operator who has the ticket can
        # resolve it back to the sanitized trace summary. Read-only and audited.
        prefix = "stepstitch:"
        if not correlation_id.startswith(prefix) or not correlation_id[len(prefix):]:
            raise HTTPException(
                status_code=400,
                detail="correlation_id must be 'stepstitch:<trace_id>'",
            )
        trace_id = correlation_id[len(prefix):]
        row = await fetchone(
            "SELECT footsteps, project_id FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        await _audit("stepstitch.by_correlation", _actor_id(admin),
                     {"correlation_id": correlation_id, "trace_id": trace_id})
        summary = build_trace_summary(trace_id, _loads(row[0]), project_id=row[1])
        return {
            "status": "ok",
            "trace_id": trace_id,
            "correlation_id": correlation_id,
            "summary": summary.as_dict(),
        }

    @router.get("/session/{trace_id}/diagnostic-summary")
    async def get_diagnostic_summary(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        row = await fetchone(
            "SELECT footsteps, project_id FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        await _audit("stepstitch.diagnostic_summary", _actor_id(admin),
                     {"trace_id": trace_id})
        summary = build_trace_summary(trace_id, _loads(row[0]), project_id=row[1])
        return {
            "status": "ok",
            "trace_id": trace_id,
            "diagnostic": {
                "summary": summary.as_dict(),
                "recommended_next_step": _recommended_next_step(summary),
                # One constant, shared with the agent packet, so a privacy claim cannot
                # drift between two places that both assert it.
                "never_included": list(NEVER_FROM_REPORTED_SESSION),
                "never_included_scope": (
                    "from the reported session. Evidence from the operator-configured "
                    "local reproduction is listed separately in the agent packet under "
                    "privacy_posture.from_reproduction."
                ),
            },
        }

    @router.get("/session/{trace_id}/privacy-posture")
    async def get_privacy_posture(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        row = await fetchone(
            "SELECT trace_metadata FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        await _audit("stepstitch.privacy_posture", _actor_id(admin), {"trace_id": trace_id})
        meta = _loads(row[0]) or {}
        scrub = meta.get("_scrub") if isinstance(meta, dict) else None
        return {
            "status": "ok",
            "trace_id": trace_id,
            "policy": scrub_policy.name,
            "scrub": scrub,
            "never_captured": list(NEVER_FROM_PRODUCTION),
            # Present only when a strict-schema profile checked this trace: says which
            # checks ran and passed ("strict_schema_passed"), never "no NPI proven".
            "schema_status": (scrub or {}).get("schema_status"),
        }

    @router.get("/session/{trace_id}/agent-packet")
    async def get_agent_packet(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        # The Safe Agent Packet: one call composing the same five already-agent-safe reads
        # (summary, replayability, privacy posture, diagnostic, Playwright repro) instead of
        # five round-trips. No new capability — every field here is already individually
        # exposed as its own MCP tool; this only removes the round-trips.
        row = await fetchone(
            "SELECT footsteps, project_id, trace_metadata FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        await _audit("stepstitch.agent_packet", _actor_id(admin), {"trace_id": trace_id})
        footsteps = _loads(row[0])
        summary = build_trace_summary(trace_id, footsteps, project_id=row[1])
        meta = _loads(row[2]) or {}
        scrub = meta.get("_scrub") if isinstance(meta, dict) else None
        # What the LOCAL reproduction revealed, if one has been run. Read from the
        # store rather than recomputed: the runner deletes its scratch dir, so this is the
        # only copy, and it was scrubbed on the way in.
        diagnostics = None
        try:
            diag_row = await fetchone(
                "SELECT diagnostics_json FROM stepstitch_diagnostics WHERE trace_id = ? "
                "ORDER BY created_at DESC LIMIT 1", (trace_id,))
            if diag_row and diag_row[0]:
                loaded = _loads(diag_row[0])
                # Only a dict is a diagnostics record. Anything else is a legacy row or a
                # store that answered a different question, and is not worth a 500.
                diagnostics = loaded if isinstance(loaded, dict) else None
        except Exception:
            # A deployed host predating migration 0008 has no such table. Missing
            # diagnostics must never cost a caller the rest of the packet.
            logger.debug("stepstitch: no diagnostics store available", exc_info=True)

        frozen: Dict[str, Any] = {}
        try:
            # The envelope digest comes from the FREEZE ROW, not from the latest
            # diagnostics record. The old latest-diagnostics heuristic served whatever run
            # wrote last — after a re-freeze or a stray diagnostics run, that is not the
            # frozen envelope, and the packet's promise to the agent ("verification reruns
            # these bytes under the same execution envelope") was false exactly when a
            # mismatch existed to detect.
            # Never the held-out script or its digest: the packet may say a held-out check
            # exists, never what it is.
            frozen_row = None
            for columns in ("sha256, execution_envelope_sha256, red_runs, red_failures, "
                            "held_out_red_verdict",
                            "sha256, execution_envelope_sha256",
                            "sha256"):   # pre-migration hosts: the packet still works
                try:
                    frozen_row = await fetchone(
                        f"SELECT {columns} FROM stepstitch_frozen_repros "
                        "WHERE trace_id = ?", (trace_id,))
                    break
                except Exception:
                    continue
            if frozen_row:
                frozen["script_sha256"] = frozen_row[0]
                if len(frozen_row) > 1 and frozen_row[1]:
                    frozen["execution_envelope_sha256"] = frozen_row[1]
                if len(frozen_row) > 4 and frozen_row[2] is not None:
                    frozen["referee"] = {
                        "red_runs": frozen_row[2], "red_failures": frozen_row[3],
                        "held_out_check": ("armed" if frozen_row[4] == "reproduced"
                                           else "not_applicable"),
                    }
        except Exception:
            logger.debug("stepstitch: no frozen-repro store available", exc_info=True)
        if diagnostics and "execution_envelope_sha256" not in frozen:
            # Fallback for stores frozen before the envelope lived on the freeze row.
            try:
                env_row = await fetchone(
                    "SELECT execution_envelope_sha256 FROM stepstitch_diagnostics "
                    "WHERE trace_id = ? ORDER BY created_at DESC LIMIT 1", (trace_id,))
                if env_row:
                    frozen["execution_envelope_sha256"] = env_row[0]
            except Exception:
                pass

        return {
            "status": "ok",
            "trace_id": trace_id,
            "agent_packet": build_agent_packet(
                trace_id=trace_id,
                summary=summary.as_dict(),
                replayability=score_trace(footsteps),
                policy_name=scrub_policy.name,
                scrub=scrub,
                recommended_next_step=_recommended_next_step(summary),
                playwright_code=await _compile(trace_id, footsteps),
                diagnostics=diagnostics,
                frozen=frozen,
            ),
        }

    @router.post("/session/{trace_id}/export-preview")
    async def post_export_preview(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        # Draft-only: builds financial-services support drafts. Sends nothing.
        row = await fetchone(
            "SELECT footsteps, project_id FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        await _audit("stepstitch.export_preview", _actor_id(admin), {"trace_id": trace_id})
        summary = build_trace_summary(trace_id, _loads(row[0]), project_id=row[1])
        drafts = export_preview(summary, adapters)
        return {"status": "ok", "trace_id": trace_id, "drafts": drafts}

    @router.post("/session/{trace_id}/financial-services-export-preview")
    async def post_financial_services_export_preview(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        row = await fetchone(
            "SELECT footsteps, project_id FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        await _audit("stepstitch.financial_services_export_preview", _actor_id(admin),
                     {"trace_id": trace_id})
        summary = build_trace_summary(trace_id, _loads(row[0]), project_id=row[1])
        drafts = export_preview(summary, adapters)
        return {
            "status": "ok",
            "trace_id": trace_id,
            "target_pack": "financial-services-support",
            "drafts": drafts,
        }

    @router.post("/session/{trace_id}/deliver")
    async def post_deliver(
        trace_id: str,
        payload: DeliverPayload,
        admin: Any = Depends(require_destructive),
        dry_run: bool = Query(True),
    ) -> Dict[str, Any]:
        # OPTIONAL governed direct-write. NOT an agent tool. Sends only the sanitized
        # export-preview draft, and only when explicitly approved + not a dry run.
        if not delivery.enabled:
            raise HTTPException(status_code=404, detail="direct-write is not enabled")
        if not payload.approved_by.strip():
            raise HTTPException(status_code=422, detail="approved_by is required")
        if not payload.idempotency_key.strip():
            raise HTTPException(status_code=422, detail="idempotency_key is required")

        row = await fetchone(
            "SELECT footsteps, project_id FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        summary = build_trace_summary(trace_id, _loads(row[0]), project_id=row[1])
        drafts = export_preview(summary, adapters)

        # Default to every target that has BOTH a draft and a configured writer.
        requested = payload.targets or [t for t in delivery.targets() if t in drafts]
        results: Dict[str, Any] = {}
        for target in requested:
            if target not in drafts:
                raise HTTPException(
                    status_code=400,
                    detail=f"no draft adapter configured for target '{target}'",
                )
            if not delivery.has(target):
                raise HTTPException(
                    status_code=400,
                    detail=f"direct-write not configured for target '{target}'",
                )
            if dry_run:
                # Exactly what would be sent — same payload as export-preview.
                results[target] = {"would_send": drafts[target]}
            else:
                try:
                    res = await delivery.deliver(
                        target, drafts[target],
                        idempotency_key=payload.idempotency_key,
                    )
                except DeliveryError as exc:
                    raise HTTPException(status_code=502, detail=str(exc)) from exc
                results[target] = res.as_dict()

        await _audit("stepstitch.deliver", _actor_id(admin), {
            "trace_id": trace_id, "targets": requested,
            "approved_by": payload.approved_by, "dry_run": dry_run,
            "idempotency_key": payload.idempotency_key,
        })
        return {"status": "ok", "trace_id": trace_id, "dry_run": dry_run, "results": results}

    @router.post("/session/{trace_id}/github/issue")
    async def post_github_issue(
        trace_id: str,
        payload: GitHubIssuePayload,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        # Repair Loop (optional). NOT an agent tool. Creates/labels a GitHub issue from the
        # sanitized summary. Off unless a github_bridge is injected.
        if github_bridge is None:
            raise HTTPException(status_code=404, detail="github bridge is not enabled")
        if not payload.approved_by.strip():
            raise HTTPException(status_code=422, detail="approved_by is required")
        row = await fetchone(
            "SELECT footsteps, project_id FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        summary = build_trace_summary(trace_id, _loads(row[0]), project_id=row[1])
        receipt = await github_bridge.create_issue(summary)
        await _audit("stepstitch.github_issue", _actor_id(admin), {
            "trace_id": trace_id, "approved_by": payload.approved_by,
            "issue_number": receipt.issue_number,
        })
        return {"status": "ok", "trace_id": trace_id, "issue": receipt.as_dict()}

    @router.post("/session/{trace_id}/github/pr")
    async def post_github_pr(
        trace_id: str,
        payload: GitHubPrPayload,
        admin: Any = Depends(require_admin),
        dry_run: bool = Query(True),
    ) -> Dict[str, Any]:
        # Opens a regression-test PR (branch + committed Playwright test). Dry-run by
        # default; admin + approved_by + idempotency_key required. NEVER merges.
        if github_bridge is None:
            raise HTTPException(status_code=404, detail="github bridge is not enabled")
        if not payload.approved_by.strip():
            raise HTTPException(status_code=422, detail="approved_by is required")
        if not payload.idempotency_key.strip():
            raise HTTPException(status_code=422, detail="idempotency_key is required")
        row = await fetchone(
            "SELECT footsteps, project_id FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        footsteps = _loads(row[0])
        summary = build_trace_summary(trace_id, footsteps, project_id=row[1])
        repro_code = await _compile(trace_id, footsteps)
        if dry_run:
            await _audit("stepstitch.github_pr", _actor_id(admin),
                         {"trace_id": trace_id, "dry_run": True,
                          "approved_by": payload.approved_by,
                          "idempotency_key": payload.idempotency_key})
            return {
                "status": "ok", "trace_id": trace_id, "dry_run": True,
                "would_open": {
                    "branch": branch_name(trace_id),
                    "test_path": regression_test_path(trace_id),
                    "title": f"[StepStitch] regression + repro for {summary.route}",
                },
            }
        receipt = await github_bridge.open_regression_pr(
            summary, repro_code, idempotency_key=payload.idempotency_key
        )
        await _audit("stepstitch.github_pr", _actor_id(admin), {
            "trace_id": trace_id, "dry_run": False,
            "pr_number": receipt.pr_number, "approved_by": payload.approved_by,
            "idempotency_key": payload.idempotency_key,
        })
        return {"status": "ok", "trace_id": trace_id, "dry_run": False,
                "pr": receipt.as_dict()}

    @router.post("/session/{trace_id}/verify")
    async def post_verify(
        trace_id: str,
        payload: VerifyPayload,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        # CI reports the repro outcome; StepStitch derives + stores the verdict. Nothing
        # here was observed by StepStitch, so the evidence grade is ASSERTED — the caller
        # is being trusted. (A local host that ran the frozen reproduction itself records a
        # MEASURED verification instead; see host.verify_fix.) The grade is derived, never
        # read from the payload: a caller claiming "signed" still lands here as asserted.
        row = await fetchone(
            "SELECT footsteps, project_id FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        footsteps = _loads(row[0])
        outcome = derive_verdict(payload.pre_passed, payload.post_passed)
        # The CI referee: recompile the reproduction NOW and compare its hash with the one
        # CI says it ran. Compilation is deterministic for a stored trace and its project
        # config, so a different hash means CI ran a different spec (or the config changed
        # since CI fetched it — either way the run is not about this reproduction).
        expected_sha = _script_sha256(await _compile(trace_id, footsteps))
        verdict = referee_verdict(
            outcome,
            expected_script_sha256=expected_sha,
            script_sha256=payload.script_sha256,
            changed_test_paths=payload.changed_test_paths,
            template_version=payload.template_version,
        )
        referee = {
            "outcome_verdict": outcome,
            "expected_script_sha256": expected_sha,
            "script_sha256": payload.script_sha256,
            "changed_test_paths": payload.changed_test_paths,
            "template_version": payload.template_version,
        }
        # Fix Memory: persist the trace's structural fingerprint now, while the body still
        # exists, so a confirmed fix stays matchable after the body is purged. structural.
        summary = build_trace_summary(trace_id, footsteps, project_id=row[1])
        fp_json = json.dumps(fix_fingerprint(summary.as_dict(), footsteps))
        await execute(
            "INSERT INTO stepstitch_verifications (id, trace_id, pre_passed, post_passed, "
            "verdict, fix_ref, run_url, fingerprint, evidence_grade, base_commit, "
            "fixed_commit, verified_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(uuid.uuid4()), trace_id, payload.pre_passed, payload.post_passed,
                verdict, payload.fix_ref, payload.run_url, fp_json,
                derive_grade(measured_by_stepstitch=False),
                payload.base_commit, payload.fixed_commit, _actor_id(admin),
                datetime.now(timezone.utc),
            ),
        )
        # The verification table has no column for the referee fields (adding one is a
        # migration), so the audit row is where they are kept: what CI claimed, what
        # StepStitch expected, and the outcome before the referee ruled.
        await _audit("stepstitch.verify", _actor_id(admin), {
            "trace_id": trace_id, "verdict": verdict, "fix_ref": payload.fix_ref,
            "fixed_commit": payload.fixed_commit, **referee,
            # Bounded in the audit trail: the first 50 paths and the true count.
            "changed_test_paths": (payload.changed_test_paths[:50]
                                   if payload.changed_test_paths is not None else None),
            "changed_test_path_count": (len(payload.changed_test_paths)
                                        if payload.changed_test_paths is not None else None),
        })
        return {
            "status": "ok", "trace_id": trace_id, "verdict": verdict,
            "pre_passed": payload.pre_passed, "post_passed": payload.post_passed,
            "fix_ref": payload.fix_ref,
            "base_commit": payload.base_commit, "fixed_commit": payload.fixed_commit,
            "evidence_grade": derive_grade(measured_by_stepstitch=False),
            "evidence_detail": GRADE_MEANING[ASSERTED],
            "referee": referee,
        }

    @router.get("/session/{trace_id}/verifications")
    async def get_verifications(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        exists = await fetchone(
            "SELECT footsteps FROM stepstitch_traces WHERE id = ?", (trace_id,)
        )
        if not exists:
            raise HTTPException(status_code=404, detail="Trace not found")
        rows = await fetchall(
            "SELECT trace_id, pre_passed, post_passed, verdict, fix_ref, run_url, "
            "created_at FROM stepstitch_verifications WHERE trace_id = ? "
            "ORDER BY created_at DESC",
            (trace_id,),
        )
        await _audit("stepstitch.verifications", _actor_id(admin), {"trace_id": trace_id})
        return {"status": "ok", "trace_id": trace_id,
                "verifications": [_verification_row(r) for r in rows]}

    def _links_table_missing(exc: BaseException) -> None:
        """A store that predates the links table is a deployment gap, not a server fault."""
        if is_older_schema(exc):
            raise HTTPException(
                status_code=503,
                detail="This host needs its database migrated before links can be saved.")

    async def _require_link_writer(actor: Any, trace_id: str) -> None:
        """An agent may write a link only if it is the 'verify' credential that posted a
        verification for THIS trace. The scope table already limits agents to 'verify';
        this narrows it to the traces it has evidence on, so a CI token cannot annotate
        failures it never ran. Operators (not agents) are unrestricted."""
        if not _is_agent(actor):
            return
        if actor.get("scope") != "verify":
            raise HTTPException(status_code=403, detail="this agent scope cannot write links")
        try:
            row = await fetchone(
                "SELECT id FROM stepstitch_verifications "
                "WHERE trace_id = ? AND verified_by = ?",
                (trace_id, _actor_id(actor)),
            )
        except Exception as exc:
            if not is_older_schema(exc):
                raise
            row = None
        if not row:
            raise HTTPException(
                status_code=403,
                detail="this agent has not verified this trace, so it cannot link it")

    @router.get("/session/{trace_id}/links")
    async def get_links(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        exists = await fetchone(
            "SELECT footsteps FROM stepstitch_traces WHERE id = ?", (trace_id,))
        if not exists:
            raise HTTPException(status_code=404, detail="Trace not found")
        try:
            rows = await fetchall(
                f"SELECT {_LINK_COLUMNS} FROM stepstitch_trace_links "
                "WHERE trace_id = ? ORDER BY created_at DESC, id DESC",
                (trace_id,),
            )
        except Exception as exc:
            if not is_older_schema(exc):
                raise
            rows = []     # a store that predates the table has no links
        await _audit("stepstitch.links_read", _actor_id(admin), {"trace_id": trace_id})
        return {"links": [_link_row(r) for r in rows or []]}

    @router.get("/events")
    async def get_events(
        after: Optional[str] = Query(None, max_length=512),
        limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        """What changed, oldest first, for a tool that polls. No report text, ever.

        Pass the ``next`` of the last page as ``after`` to continue. ``next`` is null when
        the page is empty: keep the cursor you have. An event is handed out only once it is
        at least 5 seconds old, so a write that commits late is still delivered."""
        try:
            page = await read_events(fetchall, after=after, limit=limit, now=_now())
        except CursorError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await _audit("stepstitch.events_read", _actor_id(admin),
                     {"after": bool(after), "count": len(page["events"])})
        return page

    @router.get("/session/{trace_id}/status")
    async def get_report_status(
        trace_id: str,
        as_admin: Any = Depends(_soft(require_admin)),
        as_reporter: Any = Depends(_soft(get_user_id)),
    ) -> Dict[str, Any]:
        """The reporter-safe status of one report: three keys, no report text.

        Readable by an operator (``require_admin``) or by the identity that submitted the
        trace (``get_user_id`` equals the trace's ``user_id``). Each credential is checked
        by its own dependency, so neither is widened by the other. A trace that does not
        exist and a trace the caller may not read answer identically.

        ``fixed`` is judged per failure, as on the board: a report reads ``fixed`` once any
        report of its failure has a confirmed verification, so a bug reported twice and
        proven on the older report reads ``fixed`` on both.

        Limit: in a host with one shared ingest credential, that credential can read the
        status of any trace it can name. Per-reporter isolation needs a host
        ``get_user_id`` that returns a real identity. Not in the agent
        scope table: an agent token is refused before it gets here."""
        admin_ok, admin = as_admin
        reporter_ok, reporter = as_reporter
        if not admin_ok and not reporter_ok:
            raise HTTPException(status_code=401, detail="credentials required")
        trace = await fetchone(
            "SELECT user_id, created_at, fingerprint FROM stepstitch_traces WHERE id = ?",
            (trace_id,))
        owns = (reporter is not None and trace is not None and trace[0] is not None
                and str(trace[0]) == str(reporter))
        if not trace or not (admin_ok or owns):
            raise HTTPException(status_code=404, detail="Trace not found")

        async def _rows(query: str) -> List[Any]:
            try:
                return list(await fetchall(query, (trace_id,)) or [])
            except Exception as exc:
                if not is_older_schema(exc):
                    raise
                return []     # a store that predates the table has none of it

        frozen_row = None
        try:
            frozen_row = await fetchone(
                "SELECT red_verdict, frozen_at FROM stepstitch_frozen_repros "
                "WHERE trace_id = ?", (trace_id,))
        except Exception as exc:
            if not is_older_schema(exc):
                raise
        verifications = await _rows(
            "SELECT verdict, created_at FROM stepstitch_verifications WHERE trace_id = ?")
        links = await _rows(
            "SELECT updated_at FROM stepstitch_trace_links WHERE trace_id = ?")
        # The failure's first proof, by the same rule as the board's figures and the feed.
        failure_proven_at = None
        key = failure_key(trace[2])
        if key is not None:
            try:
                failure_proven_at = (await first_proofs(fetchall)).get(key)
            except Exception as exc:
                if not is_older_schema(exc):
                    raise

        status = report_status(
            frozen={"red_verdict": frozen_row[0]} if frozen_row else None,
            verifications=[{"verdict": r[0]} for r in verifications],
            links=[{"updated_at": r[0]} for r in links],
            failure_proven=failure_proven_at is not None,
        )
        updated_at = newest_timestamp(
            [trace[1], frozen_row[1] if frozen_row else None, failure_proven_at]
            + [r[1] for r in verifications] + [r[0] for r in links])
        await _audit("stepstitch.status_read",
                     _actor_id(admin) if admin_ok else str(reporter), {"trace_id": trace_id})
        return {"trace_id": trace_id, "status": status, "updated_at": updated_at}

    @router.post("/session/{trace_id}/links")
    async def post_link(
        trace_id: str,
        body: Dict[str, Any] = Body(...),
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        # The agent check runs first so a CI token cannot tell an unknown trace from one it
        # did not verify: both are 403. Operators still get a 404 for a missing trace.
        await _require_link_writer(admin, trace_id)
        exists = await fetchone(
            "SELECT footsteps FROM stepstitch_traces WHERE id = ?", (trace_id,))
        if not exists:
            raise HTTPException(status_code=404, detail="Trace not found")
        try:
            fields = validate_link(body)
        except LinkError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        link_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        actor = _actor_id(admin)
        try:
            await execute(
                "INSERT INTO stepstitch_trace_links (id, trace_id, kind, label, url, "
                "status, created_by, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (link_id, trace_id, fields["kind"], fields["label"], fields["url"],
                 fields["status"], actor, now, now),
            )
        except Exception as exc:
            _links_table_missing(exc)
            raise
        await _audit("stepstitch.link_created", actor,
                     {"link_id": link_id, "trace_id": trace_id, "kind": fields["kind"]})
        return {"link": _link_row(
            (link_id, trace_id, fields["kind"], fields["label"], fields["url"],
             fields["status"], actor, now, now))}

    @router.put("/links/{link_id}")
    async def put_link(
        link_id: str,
        body: Dict[str, Any] = Body(...),
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        try:
            row = await fetchone(
                f"SELECT {_LINK_COLUMNS} FROM stepstitch_trace_links WHERE id = ?",
                (link_id,))
        except Exception as exc:
            _links_table_missing(exc)
            raise
        if not row:
            # An agent gets the same 403 as for a link on a trace it did not verify.
            if _is_agent(admin):
                raise HTTPException(
                    status_code=403,
                    detail="this agent has not verified this trace, so it cannot link it")
            raise HTTPException(status_code=404, detail="Link not found")
        await _require_link_writer(admin, row[1])
        try:
            changes = validate_link(body, partial=True)
        except LinkError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        now = datetime.now(timezone.utc)
        # Column names come from validate_link's fixed key set, never from the caller.
        assignments = ", ".join(f"{name} = ?" for name in changes)
        try:
            await execute(
                f"UPDATE stepstitch_trace_links SET {assignments}, updated_at = ? "
                "WHERE id = ?",
                (*changes.values(), now, link_id),
            )
        except Exception as exc:
            _links_table_missing(exc)
            raise
        actor = _actor_id(admin)
        await _audit("stepstitch.link_updated", actor,
                     {"link_id": link_id, "trace_id": row[1], "fields": sorted(changes)})
        merged = _link_row(row)
        merged.update(changes)
        merged["updated_at"] = now.isoformat()
        return {"link": merged}

    @router.get("/session/{trace_id}/similar-fixes")
    async def get_similar_fixes(
        trace_id: str,
        admin: Any = Depends(require_admin),
        limit: int = Query(5, ge=1, le=50),
    ) -> Dict[str, Any]:
        # Fix Memory: match this trace's structural fingerprint against the verified-fix corpus
        # ("you've fixed this shape before"). Read-only, audited. Fingerprints are structural
        # (templated routes + structural selectors), so this is safe on the agent surface.
        row = await fetchone(
            "SELECT footsteps, project_id FROM stepstitch_traces WHERE id = ?", (trace_id,))
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        footsteps = _loads(row[0])
        summary = build_trace_summary(trace_id, footsteps, project_id=row[1])
        new_fp = fix_fingerprint(summary.as_dict(), footsteps)
        # MEASURED evidence only. "You have fixed this shape before" is worth acting on
        # exactly to the degree the earlier fix was actually observed to work — a corpus
        # padded with fixes somebody merely reported would make this feature confidently
        # wrong, which is worse than not having it. Asserted rows stay in the table (they
        # are real history) but they do not get to advise anyone.
        rows = await fetchall(
            "SELECT trace_id, fix_ref, run_url, fingerprint, evidence_grade "
            "FROM stepstitch_verifications "
            "WHERE verdict = ? AND fingerprint IS NOT NULL AND evidence_grade IN (?, ?) "
            "ORDER BY created_at DESC LIMIT ?",
            ("confirmed_fixed", MEASURED, SIGNED, 500),
        )
        candidates: List[Dict[str, Any]] = []
        for r in rows:
            try:
                fp = _loads(r[3])
            except Exception:
                continue
            candidates.append(
                {"trace_id": r[0], "fix_ref": r[1], "run_url": r[2], "fingerprint": fp,
                 "evidence_grade": r[4]})
        matches = fix_match(new_fp, candidates, top_k=limit, exclude_trace_id=trace_id)
        await _audit("stepstitch.similar_fixes", _actor_id(admin),
                     {"trace_id": trace_id, "matches": len(matches)})
        return {"status": "ok", "trace_id": trace_id, "fingerprint": new_fp,
                "similar_fixes": matches,
                # Say what the corpus is, so nobody reads an empty result as "no such bug
                # has ever been fixed here" when it may mean "none were measured".
                "corpus": "measured evidence only (asserted verifications are excluded)"}

    async def _attestation_payload(trace_id: str, admin: Any) -> Dict[str, Any]:
        # Evidence Attestation: a canonical, tamper-evident bundle (scrub report + replayability
        # + verdict + sdk build) anyone can verify INDEPENDENTLY (recompute the hash; if signed,
        # cosign verify-blob with the tenant's key). Optionally signed by a host-injected signer
        # bound to the tenant's key — the service never holds a key. Read-only, audited, structural.
        row = await fetchone(
            "SELECT footsteps, project_id, trace_metadata FROM stepstitch_traces WHERE id = ?",
            (trace_id,))
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        footsteps = _loads(row[0])
        summary = build_trace_summary(trace_id, footsteps, project_id=row[1])
        meta = _loads(row[2]) or {}
        scrub = meta.get("_scrub") if isinstance(meta, dict) else None
        sdk_build = meta.get("sdk_build") if isinstance(meta, dict) else None
        vrow = await fetchone(
            "SELECT verdict, fix_ref, run_url, evidence_grade FROM stepstitch_verifications "
            "WHERE trace_id = ? ORDER BY created_at DESC LIMIT 1", (trace_id,))
        latest = ({"verdict": vrow[0], "fix_ref": vrow[1], "run_url": vrow[2],
                   "evidence_grade": (vrow[3] if len(vrow) > 3 else ASSERTED)}
                  if vrow else None)
        bundle = build_attestation(
            trace_id,
            summary=summary.as_dict(),
            replayability=score_trace(footsteps),
            scrub=scrub,
            never_captured=[
                "screenshots", "video", "input values", "raw URLs", "page text",
                "request/response bodies", "console messages", "network headers",
            ],
            sdk_build=sdk_build,
            latest_verification=latest,
        )
        # Guard BEFORE signing. A signed document cannot be cleaned on the way out without
        # breaking its signature, so it must be clean when it is signed — including when
        # the row it is built from predates today's detectors.
        bundle, _ = guard_outbound(bundle)
        digest = bundle_sha256(bundle)
        signature = None
        if sign_blob is not None:
            try:
                result = sign_blob(canonical_bytes(bundle))
                signature = await result if inspect.isawaitable(result) else result
            except Exception:
                logger.exception("stepstitch attestation signing failed")
                signature = None
        await _audit("stepstitch.attestation", _actor_id(admin),
                     {"trace_id": trace_id, "signed": signature is not None})
        return {
            "status": "ok", "trace_id": trace_id, "bundle": bundle,
            "bundle_sha256": digest, "signature": signature,
            "signed": signature is not None, "verify_recipe": verify_recipe(trace_id),
        }

    @router.get("/session/{trace_id}/attestation")
    async def get_attestation(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        return await _attestation_payload(trace_id, admin)

    @router.post("/attestation/verify")
    async def verify_attestation(
        payload: AttestationCheck,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        """Check a bundle someone hands back, and REFUSE it if it has been altered.

        Deliberately takes the document as input and consults nothing stored: the point of
        an attestation is that it can be checked without trusting the issuer, and a check
        that quietly re-derived the answer from our own database would prove nothing about
        the copy in the caller's hand. It re-canonicalises and rehashes exactly what it was
        given.

        A mismatch is a 422 with a plain statement, not a field on a 200 — a caller that
        forgets to read a boolean must not sail past a forged bundle.
        """
        document = dict(payload.bundle or {})
        if payload.bundle_sha256 and "bundle_sha256" not in document:
            document["bundle_sha256"] = payload.bundle_sha256
        if payload.signature and "signature" not in document:
            document["signature"] = payload.signature
        try:
            result = verify_evidence_bundle(document)
        except TamperError as exc:
            await _audit("stepstitch.attestation_verify", _actor_id(admin),
                         {"verified": False})
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        await _audit("stepstitch.attestation_verify", _actor_id(admin),
                     {"verified": True, "grade": result["evidence_grade"]})
        return {"status": "ok", **result}

    @router.get("/session/{trace_id}/attestation/download")
    async def download_attestation(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> JSONResponse:
        """The same evidence bundle as a file. An attestation is only useful if it can leave
        the console — attached to a ticket, checked into a repo, handed to an auditor."""
        payload = await _attestation_payload(trace_id, admin)
        filename = _safe_filename(trace_id, "-attestation.json")
        return JSONResponse(
            content=payload,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    async def _fixproof_payload(trace_id: str, admin: Any) -> Dict[str, Any]:
        # FixProof: the in-toto statement binding THIS fix to THIS measured evidence.
        # Built only from what was actually recorded — a row that never captured a
        # fixed commit, or a trace that was never frozen, gets a refusal, not a proof
        # with fabricated bindings. Offline verification is `stepstitch proof verify`.
        from .fixproof import build_fixproof_statement
        from .fixproof import statement_sha256 as fixproof_sha256
        from .fixproof import wrap as wrap_fixproof

        row = await fetchone(
            "SELECT footsteps, project_id, trace_metadata FROM stepstitch_traces "
            "WHERE id = ?", (trace_id,))
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        meta = _loads(row[2]) or {}
        scrub = (meta.get("_scrub") or {}) if isinstance(meta, dict) else {}
        sdk_build = meta.get("sdk_build") if isinstance(meta, dict) else None

        # Defensive column shape, same reasoning as verify_fix: a host that has not
        # migrated to 0010 yet answers the narrow query, and the answer is honest —
        # it has no commit-bearing verification to build a proof from.
        vrow = None
        for columns in ("pre_passed, post_passed, verdict, fix_ref, evidence_grade, "
                        "base_commit, fixed_commit, verified_by, fingerprint, runs, "
                        "runs_passed, held_out_result",
                        "pre_passed, post_passed, verdict, fix_ref, evidence_grade, "
                        "base_commit, fixed_commit, verified_by, fingerprint"):
            try:
                vrow = await fetchone(
                    f"SELECT {columns} FROM stepstitch_verifications WHERE trace_id = ? "
                    "AND fixed_commit IS NOT NULL ORDER BY created_at DESC LIMIT 1",
                    (trace_id,))
                break
            except Exception:
                continue
        if not vrow:
            raise HTTPException(
                status_code=409,
                detail="no verification for this trace names the fixed commit. Report "
                       "the verification with a full 40-hex fixed_commit (CI: include "
                       "fixed_commit in the /verify payload; local: pass fixed_commit "
                       "to verify-fix), then export the proof again.")

        frozen = None
        for columns in ("sha256, red_verdict, red_signature, frozen_at, frozen_by, "
                        "execution_envelope_sha256, execution_envelope_json, red_runs, "
                        "red_failures",
                        "sha256, red_verdict, red_signature, frozen_at, frozen_by, "
                        "execution_envelope_sha256, execution_envelope_json"):
            try:
                frozen = await fetchone(
                    f"SELECT {columns} FROM stepstitch_frozen_repros WHERE trace_id = ?",
                    (trace_id,))
                break
            except Exception:
                continue
        # How much evidence the verdict rests on, when both sides counted (migration
        # 0012). A proof from before says nothing rather than claiming zeros.
        referee = None
        if (len(vrow) > 11 and vrow[9] is not None and frozen is not None
                and len(frozen) > 8 and frozen[7] is not None):
            referee = {"red_runs": frozen[7], "red_failures": frozen[8],
                       "runs": vrow[9], "runs_passed": vrow[10], "held_out": vrow[11]}
        if not frozen:
            raise HTTPException(
                status_code=409,
                detail="nothing is frozen for this trace, so there is no frozen-test "
                       "digest to bind. Freeze the reproduction first, verify the fix, "
                       "then export the proof.")
        envelope_version = None
        if frozen[6]:
            try:
                envelope_version = json.loads(frozen[6]).get("envelope_schema_version")
            except (ValueError, TypeError):
                envelope_version = None

        base_commit = vrow[5]
        fixed_commit = vrow[6]
        statement = build_fixproof_statement(
            trace_id=trace_id,
            subject_name=str(row[1] or "application-under-test"),
            fixed_commit=fixed_commit,
            base_commit=base_commit,
            fingerprint=_loads(vrow[8]) if vrow[8] else None,
            red_signature=frozen[2] or "",
            red_verdict=frozen[1],
            frozen_test_sha256=frozen[0],
            frozen_at=str(frozen[3]) if frozen[3] is not None else None,
            frozen_by=frozen[4],
            envelope_sha256=frozen[5],
            envelope_schema_version=envelope_version,
            pre_passed=bool(vrow[0]),
            post_passed=None if vrow[1] is None else bool(vrow[1]),
            verdict=vrow[2],
            fix_ref=vrow[3],
            # base == fixed is a legitimate shape (a state change at one commit, like
            # the TinyTransfer fixture toggle) but it must SAY so, not imply two commits.
            fix_mechanism=("in-place change at a single commit"
                           if base_commit == fixed_commit else None),
            policy=str(scrub.get("policy") or "unknown"),
            policy_sha256=scrub.get("policy_sha256"),
            scrub_status=scrub.get("scrub_status"),
            schema_status=scrub.get("schema_status"),
            verifier_identity=str(vrow[7] or "unknown"),
            evidence_grade=vrow[4] or ASSERTED,
            issued_at=datetime.now(timezone.utc).isoformat(),
            sdk_build=sdk_build,
            referee=referee,
        )
        # Clean before it is signed — see the attestation above.
        statement, _ = guard_outbound(statement)
        signature = None
        if sign_blob is not None:
            try:
                result = sign_blob(canonical_bytes(statement))
                signature = await result if inspect.isawaitable(result) else result
            except Exception:
                logger.exception("stepstitch fixproof signing failed")
                signature = None
        document = wrap_fixproof(statement, signature)
        await _audit("stepstitch.fixproof", _actor_id(admin),
                     {"trace_id": trace_id, "fixed_commit": fixed_commit,
                      "signed": signature is not None})
        return {
            "status": "ok", "trace_id": trace_id,
            "fixproof": document,
            "statement_sha256": fixproof_sha256(statement),
            "signed": signature is not None,
        }

    @router.get("/session/{trace_id}/fixproof")
    async def get_fixproof(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        return await _fixproof_payload(trace_id, admin)

    @router.get("/session/{trace_id}/fixproof/download")
    async def download_fixproof(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> JSONResponse:
        """The proof as a file: the artifact a PR carries and a merge gate verifies."""
        payload = await _fixproof_payload(trace_id, admin)
        filename = _safe_filename(trace_id, "-fixproof.json")
        return JSONResponse(
            content=payload["fixproof"],
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @router.get("/session/{trace_id}/fragility")
    async def get_fragility(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        # Fragility Radar: which steps are most likely to break (selector brittleness +
        # templated routes), ranked worst-first. Read-only, audited, structural.
        row = await fetchone(
            "SELECT footsteps FROM stepstitch_traces WHERE id = ?", (trace_id,))
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        await _audit("stepstitch.fragility", _actor_id(admin), {"trace_id": trace_id})
        return {"status": "ok", "trace_id": trace_id, **compute_fragility_map(_loads(row[0]))}

    @router.get("/session/{trace_id}/minimal-repro")
    async def get_minimal_repro(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> Dict[str, Any]:
        # The smallest failing path (drops unrelated-route detours), compiled to Playwright.
        row = await fetchone(
            "SELECT footsteps FROM stepstitch_traces WHERE id = ?", (trace_id,))
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        mr = minimal_repro(_loads(row[0]))
        code = await _compile(trace_id, mr["footsteps"])
        await _audit("stepstitch.minimal_repro", _actor_id(admin),
                     {"trace_id": trace_id, "reduced_steps": mr["reduced_steps"]})
        return {
            "status": "ok", "trace_id": trace_id,
            "original_steps": mr["original_steps"], "reduced_steps": mr["reduced_steps"],
            "reduction_ratio": mr["reduction_ratio"], "playwright_code": code,
        }

    @router.get("/corpus")
    async def get_corpus(
        admin: Any = Depends(require_admin),
        verdict: str = Query("confirmed_fixed"),
        limit: int = Query(50, ge=1, le=500),
    ) -> Dict[str, Any]:
        # The regression corpus: every reproduced failure with the given verdict.
        if verdict not in ALL_VERDICTS:
            raise HTTPException(
                status_code=422, detail=f"unknown verdict '{verdict}'"
            )
        rows = await fetchall(
            "SELECT trace_id, pre_passed, post_passed, verdict, fix_ref, run_url, "
            "created_at FROM stepstitch_verifications WHERE verdict = ? "
            "ORDER BY created_at DESC LIMIT ?",
            (verdict, limit),
        )
        await _audit("stepstitch.corpus", _actor_id(admin), {"verdict": verdict})
        return {"status": "ok", "verdict": verdict,
                "entries": [_verification_row(r) for r in rows]}

    async def _load_shapes(limit: int) -> List[Dict[str, Any]]:
        """Read traces + their verdicts + the corpus, and cluster into failure shapes.

        All three reads are structural only — fingerprints, verdicts, fix refs — so nothing here
        can surface a trace body. The clustering itself lives in the pure `shapes` module.
        """
        # app_id comes in the same read, so every shape's apps describe exactly the traces
        # it was built from (a second read could see a different newest window).
        trace_rows = await fetchall(
            "SELECT id, fingerprint, created_at, app_id FROM stepstitch_traces "
            "WHERE fingerprint IS NOT NULL ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        verdict_rows = await fetchall(
            "SELECT trace_id, verdict FROM stepstitch_verifications "
            "ORDER BY created_at DESC LIMIT ?",
            (limit * 10,),
        )
        verdicts_by_trace: Dict[str, List[str]] = {}
        for row in verdict_rows:
            verdicts_by_trace.setdefault(row[0], []).append(row[1])

        corpus_rows = await fetchall(
            "SELECT trace_id, fix_ref, run_url, fingerprint FROM stepstitch_verifications "
            "WHERE verdict = ? AND fingerprint IS NOT NULL ORDER BY created_at DESC LIMIT ?",
            (VERDICT_CONFIRMED_FIXED, 500),
        )
        corpus: List[Dict[str, Any]] = []
        for row in corpus_rows:
            try:
                fp = _loads(row[3])
            except Exception:
                continue
            corpus.append({"trace_id": row[0], "fix_ref": row[1], "run_url": row[2],
                           "fingerprint": fp})

        traces: List[Dict[str, Any]] = []
        app_of: Dict[Any, Any] = {}
        for row in trace_rows:
            try:
                fp = _loads(row[1])
            except Exception:
                continue
            if row[3]:
                app_of[row[0]] = row[3]
            created = row[2]
            traces.append({
                "trace_id": row[0],
                "fingerprint": fp,
                "created_at": created.isoformat() if hasattr(created, "isoformat") else created,
                "verdicts": verdicts_by_trace.get(row[0], []),
            })
        # Default match weights, same as /similar-fixes — one notion of "similar" everywhere.
        shapes = cluster_shapes(traces, corpus=corpus)
        await _annotate_apps(shapes, app_of)
        return shapes

    async def _read_app_labels() -> AppLabels:
        """The operator's app names. Missing, unreadable or corrupt means no names: every app
        then shows its raw id, exactly as before names existed."""
        try:
            row = await fetchone(
                "SELECT value FROM stepstitch_config WHERE key = ?", ("app_labels",))
            if row and row[0]:
                return AppLabels.from_dict(_loads(row[0]))
        except Exception:
            logger.debug("stepstitch: app labels unavailable; showing raw ids", exc_info=True)
        return AppLabels()

    async def _annotate_apps(shapes: List[Dict[str, Any]], app_of: Dict[Any, Any]) -> None:
        """Add ``apps`` (id, name, count) to each shape, from the app of each trace the
        shapes were built from (read with them, in ``_load_shapes``)."""
        for shape in shapes:
            shape["apps"] = []
        if not shapes:
            return
        labels = await _read_app_labels()
        for shape in shapes:
            counts: Dict[str, int] = {}
            for tid in shape["trace_ids"]:
                app_id = app_of.get(tid)
                if app_id:
                    counts[app_id] = counts.get(app_id, 0) + 1
            shape["apps"] = [
                {"id": a, "name": labels.name(a), "count": n}
                for a, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]

    def _now() -> datetime:
        # Injectable so a fixed sample dataset can be viewed at the moment it was recorded.
        return clock() if clock is not None else datetime.now(timezone.utc)

    def _recent_days(span: int = 30) -> List[str]:
        """The chart's x-axis: `span` dates ending today, oldest first.

        Built here rather than inferred from the data so a day on which nothing broke is
        still a zero on the chart. Inferring the axis from the traces themselves would
        silently drop quiet days and make a bad week look like a busy one.
        """
        today = _now().date()
        return [(today - timedelta(days=n)).isoformat() for n in range(span - 1, -1, -1)]

    async def _read_by_ids(head: str, lead: tuple, ids: List[str], tail: str = "") -> List[Any]:
        """``head`` + ``IN (<ids>)`` + ``tail``, in chunks of ``_IN_CHUNK`` ids, rows
        concatenated. Reads exactly the ids asked for, with no row cap, so no row that
        matters is ever left out. A store that predates the table or column reads as no rows."""
        rows: List[Any] = []
        for start in range(0, len(ids), _IN_CHUNK):
            chunk = ids[start:start + _IN_CHUNK]
            try:
                rows.extend(await fetchall(
                    f"{head} IN ({','.join('?' for _ in chunk)}){tail}",
                    lead + tuple(chunk)) or [])
            except Exception as exc:
                if not is_older_schema(exc):
                    raise
                logger.debug("stepstitch: optional read unavailable", exc_info=True)
                return []
        return rows

    async def _annotate_times_and_links(by_trace: Dict[str, Dict[str, Any]]) -> None:
        """More batched reads for the role pages, by the loaded trace ids, aggregated in SQL:
        each shape's first confirmed verification, when its reproduction was frozen, when a
        fix last failed its proof, and its newest link. A read the store cannot answer leaves
        the defaults (None)."""
        ids = list(by_trace)
        if not ids:
            return

        def _later(old: Any, new: Any) -> bool:
            a, b = parse_time(old), parse_time(new)
            return b is not None and (a is None or b > a)

        def _iso(value: Any) -> Any:
            return value.isoformat() if hasattr(value, "isoformat") else value

        for row in await _read_by_ids(
                "SELECT trace_id, MIN(created_at) FROM stepstitch_verifications "
                "WHERE verdict = ? AND trace_id", (VERDICT_CONFIRMED_FIXED,), ids,
                " GROUP BY trace_id"):
            found, when = by_trace.get(row[0]), _iso(row[1])
            if found is not None and when and (
                    found["first_confirmed_at"] is None
                    or _later(when, found["first_confirmed_at"])):
                found["first_confirmed_at"] = when
        for row in await _read_by_ids(
                "SELECT trace_id, MAX(frozen_at) FROM stepstitch_frozen_repros "
                "WHERE trace_id", (), ids, " GROUP BY trace_id"):
            found, when = by_trace.get(row[0]), _iso(row[1])
            if found is not None and when and _later(found["frozen_at"], when):
                found["frozen_at"] = when        # the newest freeze: what a person acts on
        failed = tuple(PROOF_FAILED_ORDER)
        for row in await _read_by_ids(
                "SELECT trace_id, MAX(created_at) FROM stepstitch_verifications WHERE verdict IN ("
                + ",".join("?" for _ in failed) + ") AND trace_id", failed, ids,
                " GROUP BY trace_id"):
            found, when = by_trace.get(row[0]), _iso(row[1])
            if found is not None and when and _later(found["failed_proof_at"], when):
                found["failed_proof_at"] = when
        newest: Dict[int, Any] = {}
        for row in await _read_by_ids(
                "SELECT trace_id, kind, label, url, status, updated_at "
                "FROM stepstitch_trace_links WHERE trace_id", (), ids):
            found = by_trace.get(row[0])
            if found is None:
                continue
            when = _iso(row[5])
            if id(found) not in newest or _later(newest[id(found)], when):
                newest[id(found)] = when
                found["newest_link"] = {"kind": row[1], "label": row[2], "url": row[3],
                                        "status": row[4]}

    async def _leadership_inputs(app: Optional[str]) -> Any:
        """The failures behind the leadership figures, read over the WHOLE store (five
        aggregate reads, whatever ``limit`` the page used). Returns three values: the
        failures, the oldest stored report (``covered_since``) and the count of claimed,
        unproven failures (None without a links table).

        One row per (failure, app): first and latest report, report count, first confirmed
        verification. Failures are keyed by their shape id so the same failure under different
        apps merges; with ``app`` only that app's rows are kept, so every count is that
        app's own. Proofs are store-wide: a failure proven on any app's report is proven.
        A store that cannot answer gives no failures and no ``covered_since``."""
        try:
            traces = await fetchall(
                "SELECT fingerprint, app_id, MIN(created_at), MAX(created_at), COUNT(*) "
                "FROM stepstitch_traces WHERE fingerprint IS NOT NULL "
                "GROUP BY fingerprint, app_id") or []
            # Each failure's first proof, by the one rule the status route and the events
            # feed also read (proof.first_proofs): by the verification's own stored
            # fingerprint, which survives a purge of its trace, and through its trace.
            proven = await first_proofs(fetchall)
            oldest = await fetchall("SELECT MIN(created_at) FROM stepstitch_traces") or []
        except Exception as exc:
            if not is_older_schema(exc):
                raise
            logger.debug("stepstitch: leadership reads unavailable", exc_info=True)
            return [], None, None
        labels = await _read_app_labels()
        key_of: Dict[str, Optional[str]] = {}

        def _key(fp_text: Any) -> Optional[str]:
            if fp_text not in key_of:
                key_of[fp_text] = failure_key(fp_text)
            return key_of[fp_text]

        def _iso(value: Any) -> Any:
            return value.isoformat() if hasattr(value, "isoformat") else value

        def _before(a: Any, b: Any) -> bool:
            """a is a time and b is missing or later (times compared parsed, never as text)."""
            ta, tb = parse_time(a), parse_time(b)
            return ta is not None and (tb is None or ta < tb)

        failures: Dict[str, Dict[str, Any]] = {}
        for fp_text, app_id, first, last, count in traces:
            key = _key(fp_text)
            if key is None or (app is not None and app_id != app):
                continue
            f: Dict[str, Any] = failures.setdefault(key, {"first_seen": None, "last_seen": None,
                                          "occurrences": 0, "first_confirmed_at": None,
                                          "apps": []})
            first, last = _iso(first), _iso(last)
            if _before(first, f["first_seen"]):
                f["first_seen"] = first
            if _before(f["last_seen"], last):
                f["last_seen"] = last
            f["occurrences"] += int(count)
            f["apps"].append({"id": app_id, "name": labels.name(app_id), "count": int(count)})
        # A proof belongs to the failure, whichever app's trace was verified (as on the
        # board, where the stage is decided per failure): every failure with reports in
        # scope gets its earliest proof.
        for key, first in proven.items():
            if key in failures:
                failures[key]["first_confirmed_at"] = first
        # Failures someone says are fixed (a claimed_fixed link on any of their traces) that
        # nothing has proven, among those with reports in scope. No links table: unknown.
        claimed: Optional[int] = None
        try:
            claimed = len({
                k for k in (_key(r[0]) for r in await fetchall(
                    "SELECT DISTINCT t.fingerprint FROM stepstitch_trace_links l "
                    "JOIN stepstitch_traces t ON t.id = l.trace_id "
                    "WHERE l.status = ? AND t.fingerprint IS NOT NULL",
                    (CLAIMED_STATUS,)) or [])
                if k is not None and k in failures and k not in proven})
        except Exception as exc:
            if not is_older_schema(exc):
                raise
            logger.debug("stepstitch: claimed links unavailable", exc_info=True)
        covered = _iso(oldest[0][0]) if oldest and oldest[0] else None
        return list(failures.values()), covered, claimed

    async def _annotate_for_needs_you(shapes: List[Dict[str, Any]]) -> None:
        """Add the fields the "Needs you" grouping reads to each shape (additive keys only).

        Four reads for the whole list, never one per shape: the freeze rows, the held-out
        failures, the confirmed verifications (for when each fix was proven) and the
        footsteps of each undecided shape's first trace (for readiness). Every read is
        optional: a host without the table or column answers with defaults, and a default
        never promotes a shape. Any other database error surfaces.

        The same reads carry the facts behind each "Needs you" row's one-line reason (the
        hidden check's state, the first blocker in plain words), so the console never has to
        read every row's execution to say why it is there.
        """
        for shape in shapes:
            shape.update({"frozen": False, "red_runs": None, "red_failures": None,
                          "red_verdict": None, "held_out_check": None,
                          "held_out_failed": False, "readiness_blocking": False,
                          "blocker": None, "confirmed_at": None, "first_confirmed_at": None,
                          "frozen_at": None, "failed_proof_at": None, "newest_link": None})
        by_trace: Dict[str, Dict[str, Any]] = {}
        for shape in shapes:
            for tid in shape["trace_ids"]:
                by_trace[tid] = shape

        # Freeze rows. Pre-referee hosts have no run counts: the shape is frozen, NULL counts.
        frozen_rows: List[Any] = []
        for columns in ("trace_id, red_verdict, red_runs, red_failures, held_out_red_verdict",
                        "trace_id, red_verdict, red_runs, red_failures", "trace_id"):
            try:
                # Newest first, so a cap never drops the rows that matter now.
                frozen_rows = await fetchall(
                    f"SELECT {columns} FROM stepstitch_frozen_repros "
                    "ORDER BY frozen_at DESC LIMIT ?", (5000,)) or []
                break
            except Exception as exc:
                # A store that predates a column tries the next, shorter read. Any other
                # error is real and surfaces: it must never read as "nothing frozen".
                if not is_older_schema(exc):
                    raise
                logger.debug("stepstitch: freeze rows unavailable (%s)", columns, exc_info=True)
        for row in frozen_rows:
            hit = by_trace.get(row[0])
            if hit is None:
                continue
            # A shape is as ready as its most convincing frozen trace.
            has_counts = len(row) > 3
            runs = row[2] if has_counts else None
            failures = row[3] if has_counts else None
            verdict = row[1] if has_counts else None
            def _rank(r: Any, f: Any, v: Any) -> int:
                if isinstance(r, int) and r == f and v == "reproduced":
                    return 2
                return 1 if r is not None else 0

            # The hidden check is armed when its own red run reproduced too (the same rule
            # as /execution's referee.held_out_check). Unknown on a store without the column.
            held: Optional[str] = None
            if len(row) > 4:
                held = "armed" if row[4] == "reproduced" else "not_applicable"
            if not hit["frozen"] or _rank(runs, failures, verdict) > _rank(
                    hit["red_runs"], hit["red_failures"], hit["red_verdict"]):
                hit.update({"frozen": True, "red_verdict": verdict, "held_out_check": held,
                              "red_runs": runs, "red_failures": failures})

        # Hidden-check failures and the time of each shape's newest confirmed fix. The
        # failed-only read has no cap: a capped read could miss a failed hidden check and
        # let that shape read as ready for a fix.
        try:
            for row in await fetchall(
                    "SELECT trace_id FROM stepstitch_verifications "
                    "WHERE held_out_result = ?", ("failed",)) or []:
                if row[0] in by_trace:
                    by_trace[row[0]]["held_out_failed"] = True
        except Exception as exc:
            if not is_older_schema(exc):
                raise
            logger.debug("stepstitch: held-out results unavailable", exc_info=True)
        try:
            for row in await fetchall(
                    "SELECT trace_id, created_at FROM stepstitch_verifications "
                    "WHERE verdict = ? ORDER BY created_at DESC LIMIT ?",
                    (VERDICT_CONFIRMED_FIXED, 5000)) or []:
                found = by_trace.get(row[0])
                when = row[1].isoformat() if hasattr(row[1], "isoformat") else row[1]
                if found is not None and when and (
                        found["confirmed_at"] is None or str(when) > str(found["confirmed_at"])):
                    found["confirmed_at"] = when
        except Exception as exc:
            if not is_older_schema(exc):
                raise
            logger.debug("stepstitch: confirmation times unavailable", exc_info=True)

        await _annotate_times_and_links(by_trace)

        # Readiness: only a shape with nothing frozen can be waiting on a setting.
        pending = [s for s in shapes if s["stage"] != "fixed" and not s["frozen"]]
        if not pending:
            return
        cfg = await _repro_config()
        footsteps_of: Dict[str, Any] = {}
        ids = [s["representative_trace_id"] for s in pending]
        for start in range(0, len(ids), _IN_CHUNK):
            chunk = ids[start:start + _IN_CHUNK]
            try:
                rows = await fetchall(
                    "SELECT id, footsteps FROM stepstitch_traces WHERE id IN ("
                    + ",".join("?" for _ in chunk) + ")", tuple(chunk)) or []
            except Exception as exc:
                if not is_older_schema(exc):
                    raise
                logger.debug("stepstitch: footsteps unavailable for readiness", exc_info=True)
                continue
            for row in rows:
                try:
                    footsteps_of[row[0]] = _loads(row[1])
                except Exception:
                    continue
        for shape in pending:
            steps = footsteps_of.get(shape["representative_trace_id"])
            if not isinstance(steps, list):
                continue
            blocking = [item for item in readiness(cfg, steps, fallback_base_url=base_url)
                        if item.get("blocking") and not item.get("ready")]
            shape["readiness_blocking"] = bool(blocking)
            if blocking:
                # The first blocker in the words the failure page and the Setup page use.
                words = explain_blocker(blocking[0], steps)
                shape["blocker"] = {k: words[k] for k in ("sentence", "field", "names")}

    @router.get("/shapes")
    async def list_shapes(
        admin: Any = Depends(require_admin),
        limit: int = Query(200, ge=1, le=1000),
        app: Optional[str] = Query(None, max_length=200),
        weeks: int = Query(8, ge=1, le=26),
    ) -> Dict[str, Any]:
        # Failure Shapes: traces grouped by what actually broke, arranged into the pipeline
        # columns derived from the verdict state machine. Forty reports of one bug is one shape.
        shapes = await _load_shapes(limit)
        if app:
            # Additive filter: shapes with at least one trace from that app. Applied before
            # the board and the overview so every number on the page agrees with the list.
            shapes = [s for s in shapes if any(a["id"] == app for a in s["apps"])]
        await _annotate_for_needs_you(shapes)
        failures, covered_since, claimed = await _leadership_inputs(app)
        await _audit("stepstitch.shapes", _actor_id(admin), {"shapes": len(shapes)})
        return {"status": "ok", "stages": list(STAGE_ORDER), "shapes": shapes,
                "board": shape_board(shapes),
                # The overview's arithmetic is computed here, by the tested `metrics` module,
                # rather than re-derived by whichever client is drawing it. A dashboard that
                # quietly computes the wrong number is worse than no dashboard, and the only
                # way that stays true is if the code under test is the code that runs.
                "overview": {
                    **overview_summary(shapes, _recent_days(), STAGE_ORDER),
                    # Additive: open failures grouped by next action, and the header line's
                    # three numbers. `now` comes from the same injectable clock as the axis.
                    "needs_you": overview_needs_you(shapes),
                    "headline": overview_headline(
                        shapes, now=_now(), failures=failures, covered_since=covered_since,
                        claimed_unproven=claimed),
                    # Additive: time to a proven fix, claimed versus proven, counts by app.
                    "leadership": overview_leadership(
                        failures, now=_now(), weeks=weeks, covered_since=covered_since,
                        app=app),
                }}

    @router.get("/shapes/{shape_id}")
    async def get_shape(
        shape_id: str,
        admin: Any = Depends(require_admin),
        limit: int = Query(200, ge=1, le=1000),
    ) -> Dict[str, Any]:
        shapes = await _load_shapes(limit)
        for shape in shapes:
            if shape["shape_id"] == shape_id:
                await _audit("stepstitch.shape", _actor_id(admin), {"shape_id": shape_id})
                return {"status": "ok", "shape": shape}
        raise HTTPException(status_code=404, detail="Shape not found")

    @router.get("/session/{trace_id}/playwright")
    async def get_compiled_repro(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> JSONResponse:
        row = await fetchone(
            "SELECT footsteps FROM stepstitch_traces WHERE id = ?",
            (trace_id,),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        await _audit("stepstitch.compile", _actor_id(admin), {"trace_id": trace_id})
        footsteps = _loads(row[0])
        code = await _compile(trace_id, footsteps)
        # The pin CI checks before running anything: sha256 of the spec's exact UTF-8
        # bytes (the file CI writes). /verify recompiles and compares against this.
        return JSONResponse(
            content={"status": "ok", "trace_id": trace_id, "playwright_code": code},
            headers={SCRIPT_SHA256_HEADER: _script_sha256(code)},
        )

    @router.get("/session/{trace_id}/playwright/download")
    async def download_compiled_repro(
        trace_id: str,
        admin: Any = Depends(require_admin),
    ) -> PlainTextResponse:
        """The reproduction as a ready-to-commit ``.spec.ts``. StepStitch does not run it —
        the engineer or CI does, which is why getting it out of the console matters."""
        row = await fetchone(
            "SELECT footsteps FROM stepstitch_traces WHERE id = ?", (trace_id,))
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        await _audit("stepstitch.compile_download", _actor_id(admin), {"trace_id": trace_id})
        code = await _compile(trace_id, _loads(row[0]))
        filename = _safe_filename(trace_id, "-repro.spec.ts")
        return PlainTextResponse(
            content=code,
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"',
                     SCRIPT_SHA256_HEADER: _script_sha256(code)},
        )

    @router.delete("/session/by-user/{target_user_id}")
    async def delete_user_traces(
        target_user_id: str,
        admin: Any = Depends(require_destructive),
    ) -> Dict[str, Any]:
        # Right-to-delete: remove trace bodies AND their diagnostics and links. The diagnostics are
        # keyed by trace_id with no foreign key, so without the explicit cascade this
        # endpoint audit-logged a deletion, returned ok, and left the single richest
        # per-trace record in the store — orphaned and unreachable by any code path, which
        # is not deleted, only lost. Diagnostics go first, while the trace rows still
        # exist to resolve the join.
        try:
            await execute(
                "DELETE FROM stepstitch_diagnostics WHERE trace_id IN ("
                "SELECT id FROM stepstitch_traces WHERE user_id = ?)", (target_user_id,))
        except Exception:
            logger.debug("stepstitch: no diagnostics table to purge", exc_info=True)
        await execute("DELETE FROM stepstitch_traces WHERE user_id = ?", (target_user_id,))
        # Then the links of the deleted traces (and any other link whose trace is gone):
        # each carries an operator-written label and a URL that no read path reaches once
        # its trace is deleted.
        await delete_orphaned_links(execute)
        await _audit("stepstitch.delete_by_user", _actor_id(admin),
                     {"target_user_id": target_user_id})
        return {"status": "ok", "deleted_user_id": target_user_id}

    @router.post("/maintenance/purge-expired")
    async def purge_expired(
        admin: Any = Depends(require_destructive),
    ) -> Dict[str, Any]:
        # Split-retention cleanup: purge trace BODIES past their window. The audit
        # record of this purge is retained on the separate 5-year clock.
        deleted = await purge_expired_traces(execute=execute, fetchone=fetchone)
        await _audit("stepstitch.retention_purge", _actor_id(admin),
                     {"deleted": deleted})
        return {"status": "ok", "deleted": deleted}

    return router


def _recommended_next_step(summary: Any) -> str:
    if summary.failing_status is not None and summary.failing_status >= 500:
        return "Route to platform engineering with the generated Playwright repro."
    if summary.exception_type:
        return "Route to frontend engineering with the sanitized exception type and repro."
    if summary.replayability_grade in {"A", "B"}:
        return "Attach the repro to the support case and prioritize by affected workflow."
    return "Ask support to gather one more consented reproduction path before escalation."


def _link_row(r: Any) -> Dict[str, Any]:
    def _t(v: Any) -> Any:
        return v.isoformat() if hasattr(v, "isoformat") else v
    return {"id": r[0], "trace_id": r[1], "kind": r[2], "label": r[3], "url": r[4],
            "status": r[5], "created_by": r[6], "created_at": _t(r[7]),
            "updated_at": _t(r[8])}


# Trace ids per ``IN (...)`` read: well under every database's bind-parameter limit.
_IN_CHUNK = 200

_LINK_COLUMNS = "id, trace_id, kind, label, url, status, created_by, created_at, updated_at"


def _verification_row(r: Any) -> Dict[str, Any]:
    return {
        "trace_id": r[0],
        "pre_passed": r[1],
        "post_passed": r[2],
        "verdict": r[3],
        "fix_ref": r[4],
        "run_url": r[5],
        "created_at": r[6].isoformat() if hasattr(r[6], "isoformat") else r[6],
    }
