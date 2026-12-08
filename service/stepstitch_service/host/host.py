"""StepStitch ingest host — mounts create_stepstitch_router into a FastAPI app.

This is the thin host StepStitch's service library needs to run as a standalone product
(the library injects auth + DB; it ships no server of its own). ``build_app`` is pure and
testable (inject fakes); ``server.app`` wires it to asyncpg + env for deployment.
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import logging
import os
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, field_validator

from stepstitch_service import create_stepstitch_router, generate_playwright_test
from stepstitch_service.app_labels import AppLabels
from stepstitch_service.compiler import DEFAULT_BASE_URL
from stepstitch_service.diagnostics import SOURCE_LOCAL_REPRODUCTION, EnvelopeMismatch
from stepstitch_service.egress import REDACT, SCAN, UNTRUSTED_CONTENT_NOTICE, guard_outbound
from stepstitch_service.execution import execution_summary
from stepstitch_service.ingest_limits import IngestGuard, IngestLimits
from stepstitch_service.profiles import load_profile
from stepstitch_service.replayability import score_trace
from stepstitch_service.repro_config import ReproConfig, ReproConfigError, readiness
from stepstitch_service.router import is_older_schema as _is_older_schema
from stepstitch_service.scrubber import (
    ScrubPolicy,
    apply_scrub_overrides,
    compile_extra_redactions,
    redact_text,
)

from .agents import (
    LAST_USED_EVERY,
    list_agents,
    record_agent_use,
    register_agent,
    resolve_agent,
    revoke_agent,
    scope_allows,
)
from .auth import _bearer
from .demo import dashboard_csp, render_dashboard
from .metrics import Metrics
from .posture import posture as build_posture

_SERVICE_PREFIX = "/api/stepstitch/v1"
# Signed artifacts: editing one breaks its signature, so the egress guard reports on them
# and leaves the bytes alone.
_SIGNED_PATH = re.compile(r"/session/[^/]+/(?:attestation|fixproof)(?:/download)?$")


class AgentRegistration(BaseModel):
    name: str
    scope: str = "summaries"


class ScrubConfig(BaseModel):
    extra_redactions: list = []      # list of [label, regex] pairs
    extra_forbidden_keys: list = []  # list of metadata key names to additionally drop
    # Strict-profile allowlists: the specific static values a deny-by-default profile
    # accepts. Inert on permissive profiles (selector/route policy is profile-owned).
    approved_testids: list = []      # data-testid values a strict profile accepts
    route_templates: list = []       # route templates a strict profile accepts


class ScrubPreview(BaseModel):
    text: str = ""
    extra_redactions: Optional[list] = None  # preview candidate patterns (unsaved)


class ReproduceRequest(BaseModel):
    """Ask the local host to run a session's reproduction. Bounds are enforced again in
    the runner; these defaults keep a console click from tying up the machine."""

    runs: int = 1
    timeout_seconds: int = 120
    # FixProof bindings: WHICH code this measured verification is about. Optional — a
    # console click has no repository context — but never coerced: anything short of a
    # full 40-hex commit id is refused, because a proof subject built from a branch name
    # or an abbreviation names nothing verifiable.
    base_commit: Optional[str] = None
    fixed_commit: Optional[str] = None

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


class AppLabelsBody(BaseModel):
    """App names, keyed by app id. Validated by ``AppLabels.from_dict``."""

    apps: dict = {}


class ReproConfigBody(BaseModel):
    """The reproduction-config document. Validated by ``ReproConfig.from_dict``, which is
    where the real rules live (including the refusal to store anything credential-shaped)."""

    config: dict = {}


# apply_scrub_overrides moved to scrubber.py (stdlib-only) so the ``stepstitch policy
# verify`` CLI composes operator config with EXACTLY the function the live host uses.
# Re-exported here because the host is its historical import path.


def _actor_name(admin: Any) -> str:
    if isinstance(admin, dict):
        return str(admin.get("user_id") or admin.get("sub") or "admin")
    return str(admin)


# The browser probe shells out (~1s). The dashboard polls /admin/status, and a blocking
# second inside an async handler stalls the entire event loop — every concurrent request
# queues behind it. So: run it off the loop, and cache it. A browser is installed once,
# not per request; the TTL keeps "install it, then refresh" working without making a
# status poll pay for a subprocess.
_BROWSER_TTL_SECONDS = 60.0
# {project_dir or "": (checked_at, result)} — a key being present distinguishes "never
# probed" from "probed, and the answer was genuinely unknown". Without it an unknown result
# is never cached, so a machine where the probe cannot answer (no npx, sandboxed, parse
# failure) respawns a 30-second subprocess on EVERY status poll — reintroducing exactly the
# cost this cache was added to remove. Keyed by folder because the demo's runner folder and
# the normal working directory are different questions.
_browser_cache: dict[str, tuple[float, Optional[bool]]] = {}


def _browser_present_blocking(project_dir: Optional[Path] = None) -> Optional[bool]:
    """Is the browser a reproduction would launch installed here? ``None`` = unknown.

    Never raises: a dashboard GET must not 500 because a probe misbehaved. Unknown
    stays unknown — reporting "no browser" when we simply could not tell would send
    an operator installing something they already have.
    """
    try:
        from ..runner import _browser_identity

        if project_dir is None:
            return _browser_identity(headless=True).present
        return _browser_identity(headless=True, cwd=project_dir).present
    except Exception:
        return None


def _browser_key(project_dir: Optional[Path]) -> str:
    return str(project_dir) if project_dir is not None else ""


# One probe at most per folder at a time. The probe is cold-start slow (npx can take 15 s
# or more the first time), so a request never waits for it: it reads the cache, and when
# there is nothing fresh it starts this thread and answers "not checked yet".
_browser_inflight: dict[str, threading.Thread] = {}
_browser_lock = threading.Lock()
# Bumped when something changes the answer (the install). A probe that started before the
# bump is describing the old world, so it must not write its result.
_browser_generation: dict[str, int] = {}
# A probe that failed or could not tell is cached too, but only briefly, so it is retried
# soon and never reads as "not checked yet" forever.
_BROWSER_UNKNOWN_TTL_SECONDS = 10.0


def _browser_probe_run(key: str, project_dir: Optional[Path], generation: int) -> None:
    try:
        if project_dir is None:
            present = _browser_present_blocking()
        else:
            present = _browser_present_blocking(project_dir)
    except Exception:
        logger.debug("browser probe failed", exc_info=True)
        present = None
    stamp = time.monotonic()
    if present is None:
        stamp -= _BROWSER_TTL_SECONDS - _BROWSER_UNKNOWN_TTL_SECONDS
    with _browser_lock:
        if _browser_generation.get(key, 0) == generation:
            _browser_cache[key] = (stamp, present)
        if _browser_inflight.get(key) is threading.current_thread():
            _browser_inflight.pop(key, None)


def warm_browser_probe(project_dir: Optional[Path] = None) -> None:
    """Start the probe for this folder in the background, unless one is already running."""
    key = _browser_key(project_dir)
    with _browser_lock:
        if key in _browser_inflight:
            return
        thread = threading.Thread(
            target=_browser_probe_run,
            args=(key, project_dir, _browser_generation.get(key, 0)),
            name="stepstitch-browser-probe", daemon=True)
        _browser_inflight[key] = thread
    thread.start()


def invalidate_browser_probe(project_dir: Optional[Path] = None) -> None:
    """The browser may have just been installed: forget the answer and any probe in flight."""
    key = _browser_key(project_dir)
    with _browser_lock:
        _browser_generation[key] = _browser_generation.get(key, 0) + 1
        _browser_cache.pop(key, None)
        _browser_inflight.pop(key, None)


def _browser_lookup(project_dir: Optional[Path] = None) -> tuple[bool, Optional[bool]]:
    """``(checked, answer)``. Never waits for the probe. ``checked`` is False only when no
    probe has finished for this folder; ``answer`` None with ``checked`` True means the
    probe ran and could not tell (or failed).

    A stale answer is still returned while a fresh one is fetched in the background, so
    the console does not flicker back to "checking" every minute.
    """
    key = _browser_key(project_dir)
    hit = _browser_cache.get(key)
    ttl = _BROWSER_TTL_SECONDS
    if hit is None or (time.monotonic() - hit[0]) >= ttl:
        warm_browser_probe(project_dir)
    if hit is None:
        return False, None
    return True, hit[1]


def _browser_present_nowait(project_dir: Optional[Path] = None) -> Optional[bool]:
    """The cached answer; None for both "not checked yet" and "could not tell"."""
    return _browser_lookup(project_dir)[1]


async def _browser_present(project_dir: Optional[Path] = None) -> Optional[bool]:
    return _browser_present_nowait(project_dir)


def _wait_for_browser_probes(timeout: float = 10.0) -> None:
    """Test seam: let background probes finish so no thread outlives its test."""
    with _browser_lock:
        threads = list(_browser_inflight.values())
    for thread in threads:
        thread.join(timeout)


def _reset_browser_cache() -> None:
    """Test seam. The cache is a module global, so it would otherwise leak between
    tests in one process and make the second assertion about it meaningless."""
    _wait_for_browser_probes()
    with _browser_lock:
        _browser_cache.clear()


def _iso(value: Any) -> Optional[str]:
    """Timestamps come back as datetimes from asyncpg and as strings from SQLite."""
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _as_bool(value: Any) -> Optional[bool]:
    """SQLite stores booleans as 0/1; asyncpg returns real bools. ``None`` stays None —
    'nobody ran it' must never collapse into 'it passed'."""
    return None if value is None else bool(value)

logger = logging.getLogger("stepstitch.host")


def build_app(
    *,
    get_user_id: Callable[..., Any],
    require_admin: Callable[..., Any],
    require_destructive: Optional[Callable[..., Any]] = None,
    execute: Callable[..., Awaitable[Any]],
    fetchone: Callable[..., Awaitable[Any]],
    fetchall: Callable[..., Awaitable[Any]],
    profile: str = "financial-services-enterprise",
    retention_days: int = 30,
    draft_adapters: Optional[List[Any]] = None,
    record_writers: Optional[List[Any]] = None,
    github_bridge: Optional[Any] = None,
    audit: Optional[Callable[..., Awaitable[Any]]] = None,
    lifespan: Any = None,
    admin_token: Optional[str] = None,
    ingest_token: Optional[str] = None,
    sign_blob: Optional[Callable[..., Any]] = None,
    base_url: Optional[str] = None,
    local_mode: bool = False,
    ingest_limits: Optional[IngestLimits] = None,
    purge_interval_hours: Optional[float] = None,
    clock: Optional[Callable[[], datetime]] = None,
) -> FastAPI:
    """Build the ingest API. ``draft_adapters`` are the injected (Apache-2.0) adapters;
    ``record_writers`` enable the optional governed direct-write; ``audit`` is the audit
    sink (defaults to logging — a deployment should pass a durable store). ``clock`` is
    the router's "now" (the overview windows and the events feed's settle wait); it
    defaults to the real clock."""

    # Whether the caller gave a durable audit sink. Without one the default below only logs,
    # so the audit table never receives scrub refusals and the posture must not count them.
    audit_is_durable = audit is not None
    if audit is None:
        async def audit(action: str, actor: str, detail: dict) -> None:
            # Default: audit to logs. PRODUCTION: pass a durable sink (server/audit.py)
            # on a separate 5-year clock (Reg S-P) — see contracts/stepstitch.md.
            logger.info("stepstitch.audit action=%s actor=%s detail=%s",
                        action, actor, detail)

    # --- Agent-aware admin dependency (auth-mode-agnostic) ----------------------------
    # The scope middleware (bottom of this function) resolves `ssa_` tokens and, when the
    # scope allows the request, stamps `request.state.agent`. This wrapper lets that stamp
    # satisfy the admin dependency in BOTH auth modes — shared-token AND OIDC — so agent
    # support no longer depends on holding a shared admin token to impersonate. `/admin/*`
    # routes are unaffected: the middleware only ever stamps service-prefix requests.
    _inner_require_admin = require_admin

    async def _require_admin_or_agent(
        request: Request, authorization: Optional[str] = Header(default=None)
    ) -> Any:
        agent = getattr(request.state, "agent", None)
        if agent is not None:
            return {"user_id": f"agent:{agent['name']}", "agent_id": agent["id"],
                    "scope": agent["scope"]}
        result = _inner_require_admin(authorization)
        if inspect.isawaitable(result):
            result = await result
        return result

    require_admin = _require_admin_or_agent

    base_policy = load_profile(profile)

    async def _read_scrub_overrides() -> dict:
        row = await fetchone(
            "SELECT value FROM stepstitch_config WHERE key = ?", ("scrub_overrides",))
        if not row or not row[0]:
            return {}
        try:
            return json.loads(row[0]) or {}
        except Exception:
            return {}

    async def _strict_allowlists_configured() -> bool:
        """Is a deny-by-default profile actually usable, or only half-configured?

        Each policy the active profile turns ON needs its allowlist populated. Reporting
        on one of them while the other is empty is worse than reporting nothing: the
        operator is told they are done while every ingest is still refused.
        """
        cfg = await _read_scrub_overrides()
        policy = apply_scrub_overrides(base_policy, cfg)
        required = []
        if policy.selector_policy == "approved_testids":
            required.append(bool(policy.approved_testids))
        if policy.route_policy == "operator_templates":
            required.append(bool(policy.route_templates))
        return all(required) if required else True

    async def _scrub_policy_provider() -> ScrubPolicy:
        # The base profile, optionally TIGHTENED by stored operator overrides. Never weakens
        # the base; a read/parse failure falls back to the base policy.
        return apply_scrub_overrides(base_policy, await _read_scrub_overrides())

    # The application under test. Env-supplied (STEPSTITCH_BASE_URL) and overridable per
    # project by the stored repro config; without either, the compiler's localhost default.
    effective_base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")

    async def _read_repro_config() -> ReproConfig:
        """Stored project reproduction settings. A missing or corrupt row is not fatal —
        repro generation must never break because config could not be read."""
        try:
            row = await fetchone(
                "SELECT value FROM stepstitch_config WHERE key = ?", ("repro_config",))
        except Exception:
            return ReproConfig()
        if not row or not row[0]:
            return ReproConfig()
        try:
            return ReproConfig.from_dict(json.loads(row[0]))
        except (ValueError, TypeError):
            logger.warning("stepstitch: stored repro_config is invalid; ignoring it")
            return ReproConfig()

    router = create_stepstitch_router(
        get_user_id=get_user_id,
        require_admin=require_admin,
        require_destructive=require_destructive,
        execute=execute,
        fetchone=fetchone,
        fetchall=fetchall,
        audit=audit,
        generate_playwright_test=generate_playwright_test,
        base_url=effective_base_url,
        retention_days=retention_days,
        scrub_policy=base_policy,
        scrub_policy_provider=_scrub_policy_provider,
        repro_config_provider=_read_repro_config,
        sign_blob=sign_blob,
        draft_adapters=draft_adapters,
        record_writers=record_writers,
        github_bridge=github_bridge,
        clock=clock,
    )

    app = FastAPI(title="StepStitch ingest API", lifespan=lifespan)
    # Demo mode (host/demo_mode.enable_demo) sets app.state.demo and mounts its own routes.
    app.state.require_admin = require_admin
    app.state.audit = audit
    app.state.actor_name = _actor_name
    app.state.execute = execute
    app.state.fetchall = fetchall

    def _runner_project() -> Optional[Path]:
        """The demo's own runner folder in demo mode; None (the cwd, as always) otherwise."""
        if not getattr(app.state, "demo", False):
            return None
        from .demo_runner import runner_dir

        return runner_dir()
    app.include_router(router, prefix="/api")
    # The ingest token ships in every customer's page, so anyone can post a report. Bound
    # what that costs — size and rate — before the body is parsed. Never unlimited by
    # omission: no argument means the STEPSTITCH_INGEST_* env settings or their defaults.
    app.add_middleware(
        IngestGuard, path="/api/stepstitch/v1/session",
        limits=ingest_limits if ingest_limits is not None else IngestLimits.from_env(),
    )

    metrics = Metrics()

    @app.middleware("http")
    async def _observe(request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - start
        # Use the matched route TEMPLATE so trace ids never become label values. On an
        # unmatched path (404) record a constant sentinel rather than the raw URL, so junk
        # paths can't blow up metric label cardinality.
        route = request.scope.get("route")
        route_path = getattr(route, "path", None) or "<unmatched>"
        metrics.observe(request.method, route_path, response.status_code, elapsed)
        logger.info(json.dumps({
            "evt": "http", "method": request.method, "route": route_path,
            "status": response.status_code, "ms": round(elapsed * 1000, 2),
        }))
        # Baseline hardening on every response (a route may set stricter ones, e.g. the
        # dashboard's CSP). setdefault so a handler-supplied header is never clobbered.
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response

    @app.get("/healthz")
    async def healthz() -> dict:  # Railway healthcheck target
        # `revision` lets the post-deploy verifier confirm WHICH commit is serving, not
        # just that something answers. Railway injects RAILWAY_GIT_COMMIT_SHA; other
        # platforms can set STEPSTITCH_REVISION. Absent both, be honest about it.
        revision = (
            os.environ.get("RAILWAY_GIT_COMMIT_SHA")
            or os.environ.get("STEPSTITCH_REVISION")
            or "unknown"
        )
        return {"status": "ok", "revision": revision}

    @app.get("/metrics", response_class=PlainTextResponse)
    async def metrics_endpoint() -> str:
        return metrics.render()

    @app.get("/dashboard")
    async def dashboard() -> HTMLResponse:
        # Read-only operator UI; calls only the read/draft endpoints with the admin token
        # the operator supplies in the browser. No data is embedded server-side. A per-
        # request nonce gates the single inline <script>; default-src 'none' blocks every
        # other resource load, shrinking the blast radius of any markup-injection bug.
        # One template, two mount points (the demo console renders the same string against
        # its own read-only API) — see server/demo.py. The typeface is embedded, never
        # fetched, which is why font-src data: grants no network reach here.
        nonce = secrets.token_urlsafe(16)
        return HTMLResponse(
            content=render_dashboard(nonce, demo=False),
            headers={"Content-Security-Policy": dashboard_csp(nonce)},
        )

    @app.get("/admin/guide")
    async def admin_guide(admin: Any = Depends(require_admin)) -> dict:
        """The console guide's state. ``{"available": false}`` outside the demo."""
        from .demo_mode import DEMO_APP_ID
        from .guide import guide_state

        repo_head: Optional[str] = None
        root = getattr(app.state, "demo_repo_root", None)
        if getattr(app.state, "demo", False) and root is not None:
            from .demo_bank.repo import head_sha

            try:
                repo_head = await asyncio.to_thread(head_sha, Path(root))
            except Exception:
                repo_head = None
        state = await guide_state(
            fetchone=fetchone, fetchall=fetchall,
            demo=({"app_id": DEMO_APP_ID} if getattr(app.state, "demo", False) else None),
            repo_head=repo_head)
        store_dir = getattr(app.state, "demo_store_dir", None)
        if state.get("available") and store_dir is not None:
            # Where proof-policy.json lives, so step 4 can say where to run the check.
            state["folder"] = os.path.abspath(str(store_dir))
        return state

    @app.get("/admin/setup")
    async def admin_setup(admin: Any = Depends(require_admin)) -> dict:
        """The Setup page's four live-checked steps."""
        from .setup_state import capture_filter, setup_state

        where, params = capture_filter()
        newest = await fetchone(
            "SELECT footsteps, id, app_id FROM stepstitch_traces "
            f"WHERE {where} ORDER BY created_at DESC LIMIT 1", params)
        items: Optional[List[dict]] = None
        footsteps: List[dict] = []
        if newest:
            raw = newest[0]
            footsteps = json.loads(raw) if isinstance(raw, str) else (raw or [])
            items = readiness(await _read_repro_config(), footsteps,
                              fallback_base_url=effective_base_url)
        state = await setup_state(
            fetchone=fetchone, fetchall=fetchall,
            readiness_of_newest=items, footsteps_of_newest=footsteps)
        # Additive: which captured failure the page tests ("Save and test it" freezes it)
        # and the app it came from (the page title). The exclusion stays here, in one place.
        state["newest"] = ({"trace_id": str(newest[1]), "app_id": newest[2]}
                           if newest else None)
        return state

    @app.get("/admin/setup/ci-workflow")
    async def admin_setup_ci_workflow(admin: Any = Depends(require_admin)) -> Response:
        """The CI workflow file, as a download."""
        from stepstitch_service.github_bridge.workflow import STEPSTITCH_REPRO_WORKFLOW

        return Response(
            content=STEPSTITCH_REPRO_WORKFLOW,
            media_type="application/x-yaml; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="stepstitch-repro.yml"'})

    @app.get("/admin/blockers")
    async def admin_blockers(admin: Any = Depends(require_admin)) -> dict:
        """Setup blockers in plain words, for the console."""
        from ..blockers import BLOCKERS

        return {"blockers": BLOCKERS}

    @app.get("/admin/status")
    async def admin_status(admin: Any = Depends(require_admin)) -> dict:
        # Operator health strip: cheap counts + the active privacy posture. Admin-gated.
        async def _count(table: str) -> int:
            row = await fetchone(f"SELECT count(*) FROM {table}", ())
            return int(row[0]) if row else 0

        active = await fetchone(
            "SELECT count(*) FROM stepstitch_agents WHERE revoked = ?", (False,))
        repro_cfg = await _read_repro_config()
        return {
            "status": "ok",
            "profile": profile,
            "retention_days": retention_days,
            # Setup-checklist signals. Without a base URL every generated reproduction points
            # at localhost:3000 and cannot run in CI, so the console surfaces this directly.
            "base_url_configured": bool(
                repro_cfg.base_url or effective_base_url != DEFAULT_BASE_URL
            ),
            "repro_config_ready": bool(
                (repro_cfg.base_url or effective_base_url != DEFAULT_BASE_URL)
                and not repro_cfg.is_empty()
            ),
            "traces": await _count("stepstitch_traces"),
            "audit_events": await _count("stepstitch_audit"),
            "agents_total": await _count("stepstitch_agents"),
            "agents_active": int(active[0]) if active else 0,
            # Whether CI has ever reported a repro outcome. The console's setup checklist reads
            # this to know if the loop is closed — without it, the verified-fix corpus can never
            # fill and Fix Memory has nothing to match against.
            "verifications": await _count("stepstitch_verifications"),
            # The per-item setup picture, not just a boolean. The console used to say
            # "reproduction config: not ready" and leave the operator to guess WHICH of
            # base URL / route params / form values / auth fixture was missing.
            "readiness": readiness(
                repro_cfg, [], fallback_base_url=effective_base_url),
            # A generated test cannot run without a browser, and that is invisible from
            # the API until something fails. Checked here (cheap, no subprocess) so the
            # setup panel can name it like any other missing prerequisite.
            "browser_available": await _browser_present(_runner_project()),
            # Deny-by-default profiles refuse EVERY semantic selector and route until an
            # operator names static values. That is correct, and silently catastrophic if
            # nobody told the operator — so the strip says it outright.
            #
            # BOTH lists are required, not just testids: financial-services-strict sets
            # route_policy="operator_templates" as well, and route_templates defaults to
            # empty. Approving testids alone leaves every route unmatched, so every ingest
            # still 422s — while a testids-only check would cheerfully report "configured".
            # A half-configured tenant is exactly the state this field exists to expose.
            "strict_schema": base_policy.strict_schema_active,
            "strict_allowlists_configured": (
                await _strict_allowlists_configured()
                if base_policy.strict_schema_active else None
            ),
            # StepStitch Local pairing. In local mode the credentials are generated, so the
            # console can hand the developer a ready-to-paste snippet instead of asking them
            # to copy a token out of a terminal. Gated three ways: local mode only, admin
            # only, and loopback-only binding — a deployed host never returns this.
            "local_mode": local_mode,
            "local_ingest_token": ingest_token if local_mode else None,
        }

    @app.get("/admin/posture")
    async def admin_posture(admin: Any = Depends(require_admin)) -> dict:
        # The Security page's facts. Admin-gated; keys the host cannot back are absent.
        return await build_posture(
            fetchone=fetchone, fetchall=fetchall, profile=profile,
            retention_days=retention_days, purge_interval_hours=purge_interval_hours,
            count_scrub_refusals=audit_is_durable)

    # --- Scrub-policy editor (operator config; only ever TIGHTENS the base profile) ---
    @app.get("/admin/config/scrub")
    async def get_scrub_config(admin: Any = Depends(require_admin)) -> dict:
        cfg = await _read_scrub_overrides()
        return {
            "status": "ok",
            "base_profile": base_policy.name,
            # Tells the console whether the strict allowlist editors apply, without
            # the page inferring anything from the profile NAME.
            "strict_schema": base_policy.strict_schema_active,
            "extra_redactions": cfg.get("extra_redactions", []),
            "extra_forbidden_keys": cfg.get("extra_forbidden_keys", []),
            "approved_testids": cfg.get("approved_testids", []),
            "route_templates": cfg.get("route_templates", []),
        }

    @app.put("/admin/config/scrub")
    async def put_scrub_config(req: ScrubConfig, admin: Any = Depends(require_admin)) -> dict:
        patterns = []
        for item in req.extra_redactions:
            if not (isinstance(item, (list, tuple)) and len(item) == 2):
                raise HTTPException(status_code=400,
                                    detail="each redaction must be [label, regex]")
            label, raw = str(item[0]), str(item[1])
            try:
                re.compile(raw)  # reject the whole save on a bad pattern
            except re.error as exc:
                raise HTTPException(status_code=400,
                                    detail=f"invalid regex for '{label}': {exc}")
            patterns.append([label, raw])
        keys = [str(k) for k in req.extra_forbidden_keys]
        testids = [str(t) for t in req.approved_testids]
        templates = [str(t) for t in req.route_templates]
        cfg = {
            "extra_redactions": patterns,
            "extra_forbidden_keys": keys,
            "approved_testids": testids,
            "route_templates": templates,
        }
        await execute("DELETE FROM stepstitch_config WHERE key = ?", ("scrub_overrides",))
        await execute(
            "INSERT INTO stepstitch_config (key, value, updated_at, updated_by) "
            "VALUES (?, ?, ?, ?)",
            ("scrub_overrides", json.dumps(cfg), datetime.now(timezone.utc),
             _actor_name(admin)),
        )
        await audit("stepstitch.scrub_config_update", _actor_name(admin),
                    {"patterns": len(patterns), "forbidden_keys": len(keys),
                     "approved_testids": len(testids), "route_templates": len(templates)})
        return {"status": "ok", **cfg}

    # --- Reproduction config (project settings the compiler needs; never credentials) ---
    @app.get("/admin/config/repro")
    async def get_repro_config(admin: Any = Depends(require_admin)) -> dict:
        cfg = await _read_repro_config()
        return {
            "status": "ok",
            "config": cfg.as_dict(),
            # The env-supplied fallback, so the console can show where repros point today
            # even when no project override is stored.
            "env_base_url": effective_base_url if effective_base_url != DEFAULT_BASE_URL else None,
            "default_base_url": DEFAULT_BASE_URL,
            # Trace-independent readiness (no footsteps → base URL + auth only).
            "readiness": readiness(
                cfg, [],
                fallback_base_url=(
                    effective_base_url if effective_base_url != DEFAULT_BASE_URL else None
                ),
            ),
        }

    @app.put("/admin/config/repro")
    async def put_repro_config(
        req: ReproConfigBody, admin: Any = Depends(require_admin)
    ) -> dict:
        # Validation lives in the service core so the rules (including the refusal to store
        # anything credential-shaped) are the same wherever config arrives from.
        try:
            cfg = ReproConfig.from_dict(req.config)
        except ReproConfigError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        doc = cfg.as_dict()
        await execute("DELETE FROM stepstitch_config WHERE key = ?", ("repro_config",))
        await execute(
            "INSERT INTO stepstitch_config (key, value, updated_at, updated_by) "
            "VALUES (?, ?, ?, ?)",
            ("repro_config", json.dumps(doc), datetime.now(timezone.utc),
             _actor_name(admin)),
        )
        # Audit the SHAPE of the change, never the values.
        await audit("stepstitch.repro_config_update", _actor_name(admin),
                    {"settings": sorted(doc.keys()),
                     "route_params": len(cfg.route_params),
                     "input_values": len(cfg.input_by_selector) + len(cfg.input_by_kind)})
        return {"status": "ok", "config": doc}

    # --- App names (plain text; an app without one shows its raw id) ---
    @app.get("/admin/config/apps")
    async def get_app_labels(admin: Any = Depends(require_admin)) -> dict:
        labels = AppLabels()
        try:
            row = await fetchone(
                "SELECT value FROM stepstitch_config WHERE key = ?", ("app_labels",))
            if row and row[0]:
                labels = AppLabels.from_dict(json.loads(row[0]))
        except Exception:
            logger.warning("stepstitch: stored app_labels could not be read; showing none")
        try:
            rows = await fetchall(
                "SELECT DISTINCT app_id FROM stepstitch_traces ORDER BY app_id LIMIT ?",
                (500,)) or []
        except Exception as exc:
            if not _is_older_schema(exc):
                raise
            rows = []
        return {"status": "ok", **labels.as_dict(), "seen": [r[0] for r in rows if r[0]]}

    @app.put("/admin/config/apps")
    async def put_app_labels(
        req: AppLabelsBody, admin: Any = Depends(require_admin)
    ) -> dict:
        try:
            labels = AppLabels.from_dict({"apps": req.apps})
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        doc = labels.as_dict()
        await execute("DELETE FROM stepstitch_config WHERE key = ?", ("app_labels",))
        await execute(
            "INSERT INTO stepstitch_config (key, value, updated_at, updated_by) "
            "VALUES (?, ?, ?, ?)",
            ("app_labels", json.dumps(doc), datetime.now(timezone.utc), _actor_name(admin)),
        )
        # Audit the SHAPE of the change, never the names.
        await audit("stepstitch.app_labels_update", _actor_name(admin),
                    {"apps": len(labels.apps)})
        return {"status": "ok", **doc}

    @app.post("/admin/scrub/preview")
    async def scrub_preview(req: ScrubPreview, admin: Any = Depends(require_admin)) -> dict:
        # Preview UNSAVED candidate patterns when supplied; else the active saved policy.
        if req.extra_redactions is not None:
            policy = apply_scrub_overrides(base_policy,
                                           {"extra_redactions": req.extra_redactions})
        else:
            policy = await _scrub_policy_provider()
        redacted, kinds = redact_text(req.text or "", compile_extra_redactions(policy))
        return {"status": "ok", "input": req.text, "redacted": redacted, "kinds": kinds}

    # --- Execution state (available on EVERY host) ------------------------------------
    @app.get("/admin/session/{trace_id}/execution")
    async def session_execution(trace_id: str,
                                admin: Any = Depends(require_admin)) -> dict:
        """How far execution actually got for this trace, and the evidence for it.

        The product could already answer "what verdict was recorded" four different
        ways, but not the question an operator actually asks first: *is this thing
        runnable, and did anyone run it?* A compiled draft missing its base URL looked
        identical to one measured red and fixed. This is that projection — derived,
        stored nowhere, and it changes none of the existing state machines.
        """
        row = await fetchone(
            "SELECT footsteps, trace_metadata FROM stepstitch_traces WHERE id = ?",
            (trace_id,))
        if not row:
            raise HTTPException(status_code=404, detail="Trace not found")
        footsteps = json.loads(row[0]) if isinstance(row[0], str) else (row[0] or [])
        meta = json.loads(row[1]) if isinstance(row[1], str) else (row[1] or {})
        cfg = await _read_repro_config()
        items = readiness(cfg, footsteps, fallback_base_url=effective_base_url)

        frozen_row = await fetchone(
            "SELECT red_verdict, sha256, frozen_at FROM stepstitch_frozen_repros "
            "WHERE trace_id = ?", (trace_id,))
        frozen = ({"red_verdict": frozen_row[0], "sha256": frozen_row[1],
                   "frozen_at": _iso(frozen_row[2])} if frozen_row else None)

        # The referee's numbers (migration 0012), for the console's "Run the test 5 times"
        # guard and its plain-words results. Additive and read defensively: a store that
        # predates the columns, or a host whose freeze glue leaves them NULL, gives None,
        # which the console shows as "not run yet", never as done.
        referee = None
        try:
            ref_row = await fetchone(
                "SELECT red_runs, red_failures, held_out_red_verdict "
                "FROM stepstitch_frozen_repros WHERE trace_id = ?", (trace_id,))
        except Exception as exc:
            # Only a store without the 0012 columns reads as "not run yet". Any other
            # failure would silently re-offer "Run the test 5 times" on a red trace.
            if not _is_older_schema(exc):
                raise
            ref_row = None
        if (ref_row and isinstance(ref_row[0], int) and isinstance(ref_row[1], int)
                and not isinstance(ref_row[0], bool)):
            referee = {"red_runs": ref_row[0], "red_failures": ref_row[1],
                       "held_out_check": ("armed" if ref_row[2] == "reproduced"
                                          else "not_applicable"),
                       # Additive: rows frozen before a dead app stopped counting as red
                       # can store 5/5 for a page that never opened. The console wants the
                       # frozen verdict too before it calls a red unanimous.
                       "red_verdict": frozen["red_verdict"] if frozen else None}
        latest_fix = None
        try:
            fix_row = await fetchone(
                "SELECT fixed_commit, runs, runs_passed, held_out_result, created_at "
                "FROM stepstitch_verifications WHERE trace_id = ? AND verdict = ? "
                "ORDER BY created_at DESC LIMIT 1", (trace_id, "confirmed_fixed"))
        except Exception as exc:
            if not _is_older_schema(exc):
                raise
            fix_row = None
        if fix_row:
            latest_fix = {"verdict": "confirmed_fixed", "fixed_commit": fix_row[0],
                          "runs": fix_row[1], "runs_passed": fix_row[2],
                          "held_out_result": fix_row[3], "created_at": _iso(fix_row[4])}

        verif_rows = await fetchall(
            "SELECT pre_passed, post_passed, verdict, evidence_grade, created_at "
            "FROM stepstitch_verifications WHERE trace_id = ? "
            "ORDER BY created_at DESC LIMIT 20", (trace_id,))
        verifications = [
            {"pre_passed": _as_bool(r[0]), "post_passed": _as_bool(r[1]),
             "verdict": r[2], "evidence_grade": r[3], "created_at": _iso(r[4])}
            for r in verif_rows
        ]

        await audit("stepstitch.execution_state", _actor_name(admin),
                    {"trace_id": trace_id})
        scrub = meta.get("_scrub") if isinstance(meta, dict) else None
        summary = execution_summary(items, frozen=frozen, verifications=verifications)
        # Additive: each blocker in plain words, from the one table (blockers.py), so the
        # console says exactly what the Setup page, the agent packet and the CLI say.
        from ..blockers import explain

        for blocker in summary.get("blockers") or []:
            words = explain(blocker, footsteps)
            blocker["explained"] = {k: words[k] for k in ("sentence", "missing", "names",
                                                          "field")}
        return {
            "status": "ok",
            "trace_id": trace_id,
            **summary,
            "readiness": items,
            "verifications": verifications,
            "referee": referee,
            "latest_fix": latest_fix,
            # The evidence panel: the honest per-trace stamps, in one read.
            "profile": profile,
            "schema_status": (scrub or {}).get("schema_status"),
            "scrub_status": (scrub or {}).get("scrub_status"),
            # Reproduction diagnostics are operator-configured, so StepStitch cannot
            # certify what the target app printed — this says so rather than implying
            # an assurance it does not have.
            "customer_data_status": "not_verified",
            # Score AND the reasons for it: a grade with no explanation is a number
            # an operator cannot act on.
            "replayability": score_trace(footsteps),
        }

    # --- Reproduce locally (StepStitch Local only) --------------------------------------
    # Executing a browser test is a local-developer action, not something a deployed,
    # multi-tenant host should do on request: it spawns processes and reaches the network.
    # So the route exists ONLY in local mode, where the host is the developer's own machine
    # bound to loopback. A deployed host has no such endpoint at all.
    if local_mode:

        @app.post("/admin/session/{trace_id}/reproduce")
        async def reproduce_locally(trace_id: str, req: ReproduceRequest,
                                    admin: Any = Depends(require_admin)) -> dict:
            from ..runner import RunnerError, refusal_detail, run_reproduction

            row = await fetchone(
                "SELECT footsteps FROM stepstitch_traces WHERE id = ?", (trace_id,))
            if not row:
                raise HTTPException(status_code=404, detail="Trace not found")
            footsteps = json.loads(row[0]) if isinstance(row[0], str) else row[0]
            cfg = await _read_repro_config()
            app_url = cfg.base_url or effective_base_url
            script = generate_playwright_test(trace_id, footsteps, app_url, config=cfg)
            items = readiness(cfg, footsteps, fallback_base_url=effective_base_url)

            await audit("stepstitch.reproduce", _actor_name(admin),
                        {"trace_id": trace_id, "runs": req.runs})
            try:
                result = await asyncio.to_thread(
                    run_reproduction,
                    session_id=trace_id, script=script, base_url=app_url,
                    readiness=items, runs=req.runs, timeout_seconds=req.timeout_seconds,
                    project_dir=_runner_project(),
                )
            except (RunnerError, EnvelopeMismatch) as exc:
                # A refusal is an answer, not a server fault: say what and why.
                return {"status": "refused", "detail": refusal_detail(exc)}
            payload = result.as_dict()
            payload["status"] = "ok"
            return payload

        async def _store_diagnostics(trace_id: str, result: Any) -> None:
            """Persist what the local reproduction run revealed, if anything.

            The runner deletes its scratch directory when a run ends, so this is the only
            place the record survives. Diagnostics are the extra, never the product: a
            failure to store them must not disturb a verdict that was correctly measured.
            """
            record = getattr(result, "diagnostics", None)
            if not record:
                return
            try:
                # Replace, never append — the same discipline the freeze row four lines
                # below already had. Only the newest record is ever read (the packet's
                # ORDER BY … LIMIT 1), so every appended row was unreachable dead weight
                # in the one table that also had no retention clock: unbounded growth of
                # exactly the data with the strongest reason to be bounded.
                await execute("DELETE FROM stepstitch_diagnostics WHERE trace_id = ?",
                              (trace_id,))
                await execute(
                    "INSERT INTO stepstitch_diagnostics (id, trace_id, run_id, source, "
                    "schema_version, script_sha256, execution_envelope_sha256, "
                    "diagnostics_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (str(uuid.uuid4()), trace_id, str(uuid.uuid4()),
                     record.get("source", SOURCE_LOCAL_REPRODUCTION),
                     int(record.get("schema_version", 1)),
                     result.script_sha256, result.execution_envelope_sha256,
                     json.dumps(record), datetime.now(timezone.utc)),
                )
            except Exception:
                logger.warning("stepstitch: could not store reproduction diagnostics",
                               exc_info=True)

        # --- The agent loop: freeze, hand off, then judge with the frozen bytes ---------
        @app.post("/admin/session/{trace_id}/freeze")
        async def freeze_reproduction(trace_id: str, req: ReproduceRequest,
                                      admin: Any = Depends(require_admin)) -> dict:
            """Record the exact reproduction that will judge a fix, and measure the red run.

            Called before handing a session to an agent. Without a measured red run there
            is nothing to prove a fix against, so this runs the reproduction first and
            stores what it observed — the verdict is never taken on trust later.
            """
            from ..fixcheck import failure_signature
            from ..runner import (
                REFEREE_RUNS,
                REPRODUCED,
                RunnerError,
                referee_counts,
                refusal_detail,
                run_reproduction,
            )

            row = await fetchone(
                "SELECT footsteps FROM stepstitch_traces WHERE id = ?", (trace_id,))
            if not row:
                raise HTTPException(status_code=404, detail="Trace not found")
            footsteps = json.loads(row[0]) if isinstance(row[0], str) else row[0]
            cfg = await _read_repro_config()
            app_url = cfg.base_url or effective_base_url
            script = generate_playwright_test(trace_id, footsteps, app_url, config=cfg)
            items = readiness(cfg, footsteps, fallback_base_url=effective_base_url)
            # The referee's floor: a caller may ask for more runs, never fewer.
            runs = max(req.runs, REFEREE_RUNS)

            try:
                red = await asyncio.to_thread(
                    run_reproduction,
                    session_id=trace_id, script=script, base_url=app_url,
                    readiness=items, runs=runs, timeout_seconds=req.timeout_seconds,
                    project_dir=_runner_project(),
                    # The red run is where the failure is actually present, so it is the
                    # run worth inspecting deeply — a green run has nothing to diagnose.
                    diagnostics=True,
                )
            except (RunnerError, EnvelopeMismatch) as exc:
                return {"status": "refused", "detail": refusal_detail(exc)}

            if red.verdict == "needs_setup":
                # Nothing ran, so there is nothing to freeze. Writing this row would
                # record a referee that never refereed — a red baseline whose "failure"
                # is the machine — and the session would read ready-for-agent with a
                # fabricated signature the moment the browser came back.
                return {
                    "status": "ok", "trace_id": trace_id,
                    "ready_for_agent": False, "red": red.as_dict(),
                    "detail": "this machine cannot run the reproduction, so nothing was "
                              f"frozen: {red.detail}",
                }

            signature = ""
            for attempt in red.runs:
                if not attempt.passed and attempt.transcript:
                    signature = failure_signature(attempt.transcript)
                    if signature:
                        break

            await _store_diagnostics(trace_id, red)
            counts = referee_counts(red)
            unanimous_red = red.verdict == REPRODUCED and counts["unanimous"]

            # The held-out test: the same steps under a stricter oracle, frozen beside the
            # visible test and never served to an agent. Armed only if it, too, caught the
            # failure; a held-out test that passes on the broken app judges nothing.
            held_script, held_digest, held_verdict = None, None, None
            if red.verdict == REPRODUCED:
                held_script = generate_playwright_test(trace_id, footsteps, app_url,
                                                       config=cfg, strict_oracle=True)
                held_digest = hashlib.sha256(held_script.encode("utf-8")).hexdigest()
                try:
                    held = await asyncio.to_thread(
                        run_reproduction,
                        session_id=trace_id, script=held_script, base_url=app_url,
                        readiness=items, runs=runs, timeout_seconds=req.timeout_seconds,
                        project_dir=_runner_project(),
                    )
                    held_verdict = held.verdict
                except (RunnerError, EnvelopeMismatch):
                    held_verdict = None   # recorded as not armed, never as a pass
            held_armed = held_verdict == REPRODUCED

            digest = hashlib.sha256(script.encode("utf-8")).hexdigest()
            now = datetime.now(timezone.utc)
            await execute("DELETE FROM stepstitch_frozen_repros WHERE trace_id = ?",
                          (trace_id,))
            await execute(
                "INSERT INTO stepstitch_frozen_repros (trace_id, script, sha256, "
                "red_verdict, red_signature, frozen_at, frozen_by, "
                "execution_envelope_sha256, execution_envelope_json, red_runs, "
                "red_failures, held_out_script, held_out_sha256, held_out_red_verdict) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (trace_id, script, digest, red.verdict, signature, now,
                 _actor_name(admin),
                 # HOW the red run was configured, pinned beside the bytes it judges. The
                 # JSON is the full record so a later refusal can say which field moved.
                 red.execution_envelope_sha256 or None,
                 json.dumps(red.execution_envelope) if red.execution_envelope else None,
                 counts["runs"], counts["failed"], held_script, held_digest, held_verdict),
            )
            await audit("stepstitch.freeze", _actor_name(admin),
                        {"trace_id": trace_id, "sha256": digest,
                         "red_verdict": red.verdict, "runs": counts["runs"],
                         "failed": counts["failed"], "held_out_armed": held_armed})
            if unanimous_red:
                detail = ("the failure was measured in every run and the test is frozen — "
                          "an agent may change the application, not this test.")
            elif red.verdict == REPRODUCED:
                detail = (f"the failure was seen in {counts['failed']} of {counts['runs']} "
                          f"run(s); an agent gets a reproduction only after {REFEREE_RUNS} "
                          "runs that all fail.")
            else:
                detail = ("the failure was NOT observed, so there is nothing to prove a fix "
                          f"against yet: {red.detail}")
            return {
                "status": "ok", "trace_id": trace_id, "script_sha256": digest,
                "red": red.as_dict(),
                "ready_for_agent": unanimous_red,
                "confidence": {"runs": counts["runs"], "failed": counts["failed"],
                               "unanimous": counts["unanimous"]},
                # Whether a held-out check exists, never what it is.
                "held_out": "armed" if held_armed else "not_applicable",
                "detail": detail,
            }

        @app.post("/admin/session/{trace_id}/verify-fix")
        async def verify_fix(trace_id: str, req: ReproduceRequest,
                             admin: Any = Depends(require_admin)) -> dict:
            """Rerun the frozen reproduction after a change and say what was observed."""
            from ..fixcheck import FIXED, UNABLE_TO_VERIFY, derive_fix_verdict, judge_held_out
            from ..runner import (
                REFEREE_RUNS,
                REPRODUCED,
                RunnerError,
                referee_counts,
                refusal_detail,
                run_reproduction,
            )

            # Columns are selected defensively: a host that has not migrated yet answers a
            # narrower shape, and verification must not break on it.
            frozen = None
            for columns in (
                "script, sha256, red_verdict, red_signature, execution_envelope_sha256, "
                "execution_envelope_json, red_runs, red_failures, held_out_script, "
                "held_out_sha256, held_out_red_verdict",
                "script, sha256, red_verdict, red_signature, execution_envelope_sha256, "
                "execution_envelope_json",
                "script, sha256, red_verdict, red_signature",
            ):
                try:
                    frozen = await fetchone(
                        f"SELECT {columns} FROM stepstitch_frozen_repros "
                        "WHERE trace_id = ?", (trace_id,))
                    break
                except Exception:
                    continue
            if not frozen:
                return {
                    "status": "ok", "verdict": UNABLE_TO_VERIFY,
                    "detail": "nothing is frozen for this session. Freeze the reproduction "
                              "first so the same test judges before and after the change.",
                }
            script, digest, red_verdict, red_signature = (
                frozen[0], frozen[1], frozen[2], frozen[3] or "")
            frozen_envelope_sha = frozen[4] if len(frozen) > 4 else None
            # The stored record is EXPLANATORY only: check_envelope validates it against
            # the digest before letting it name fields, so parse failures degrade to the
            # prefix-only refusal rather than blocking anything. The digest still decides.
            frozen_envelope_record = None
            if len(frozen) > 5 and frozen[5]:
                try:
                    frozen_envelope_record = json.loads(frozen[5])
                except (ValueError, TypeError):
                    logger.warning("stepstitch: stored envelope record for %s is not "
                                   "valid JSON; refusals fall back to digest prefixes",
                                   trace_id)

            red_runs = frozen[6] if len(frozen) > 6 else None
            red_failures = frozen[7] if len(frozen) > 7 else None
            held_script = frozen[8] if len(frozen) > 8 else None
            held_digest = frozen[9] if len(frozen) > 9 else None
            held_armed = bool(held_script and held_digest and len(frozen) > 10
                              and frozen[10] == REPRODUCED)
            runs = max(req.runs, REFEREE_RUNS)

            cfg = await _read_repro_config()
            app_url = cfg.base_url or effective_base_url
            try:
                after = await asyncio.to_thread(
                    run_reproduction,
                    session_id=trace_id, script=script, base_url=app_url,
                    # The freeze enforced: these bytes, or nothing.
                    expected_sha256=digest,
                    # …and the same experiment. NULL (frozen before envelopes were stored)
                    # degrades to script-only enforcement rather than refusing: a refusal
                    # would force a re-freeze, and re-freezing after the agent has edited
                    # the app destroys the red baseline — the one irreplaceable artefact.
                    # The degradation is REPORTED (envelope_enforced below), never silent.
                    expected_envelope_sha256=frozen_envelope_sha or None,
                    expected_envelope_record=frozen_envelope_record,
                    readiness=readiness(cfg, [], fallback_base_url=effective_base_url),
                    runs=runs, timeout_seconds=req.timeout_seconds,
                    project_dir=_runner_project(),
                )
            except (RunnerError, EnvelopeMismatch) as exc:
                return {"status": "refused", "detail": refusal_detail(exc)}

            verdict = derive_fix_verdict(red_verdict=red_verdict,
                                         red_signature=red_signature, after=after,
                                         envelope_enforced=bool(frozen_envelope_sha))
            green = referee_counts(after)

            # The held-out test judges only a visible pass, under the same pins: its own
            # frozen bytes and the frozen envelope.
            held = None
            if verdict.verdict == FIXED and held_armed and isinstance(held_script, str):
                try:
                    held = await asyncio.to_thread(
                        run_reproduction,
                        session_id=trace_id, script=held_script, base_url=app_url,
                        expected_sha256=held_digest,
                        expected_envelope_sha256=frozen_envelope_sha or None,
                        expected_envelope_record=frozen_envelope_record,
                        readiness=readiness(cfg, [], fallback_base_url=effective_base_url),
                        runs=runs, timeout_seconds=req.timeout_seconds,
                        project_dir=_runner_project(),
                    )
                except (RunnerError, EnvelopeMismatch) as exc:
                    return {"status": "refused", "detail": refusal_detail(exc)}
            verdict, held_result = judge_held_out(verdict, held=held, armed=held_armed)

            # A fix StepStitch watched fail and then pass belongs in the corpus as MEASURED
            # evidence — the whole point of the local runner. Only a real red-to-green is
            # recorded: 'still failing', 'different failure' and 'unable to verify' are not
            # fixes, and writing them here would quietly inflate the corpus.
            if verdict.verdict == FIXED:
                from ..evidence import derive_grade
                from ..fix_memory import fingerprint as fix_fingerprint
                from ..integrations.base import build_trace_summary

                trace_row = await fetchone(
                    "SELECT footsteps, project_id FROM stepstitch_traces WHERE id = ?",
                    (trace_id,))
                fp_json = None
                if trace_row:
                    steps = (json.loads(trace_row[0])
                             if isinstance(trace_row[0], str) else trace_row[0])
                    summary = build_trace_summary(trace_id, steps,
                                                  project_id=trace_row[1])
                    fp_json = json.dumps(fix_fingerprint(summary.as_dict(), steps))
                await execute(
                    "INSERT INTO stepstitch_verifications (id, trace_id, pre_passed, "
                    "post_passed, verdict, fix_ref, run_url, fingerprint, evidence_grade, "
                    "base_commit, fixed_commit, verified_by, runs, runs_passed, "
                    "held_out_result, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (str(uuid.uuid4()), trace_id, False, True, "confirmed_fixed",
                     None, None, fp_json,
                     # measured_by_stepstitch=True: both runs happened here, under the
                     # frozen script, with no caller asked to vouch for either.
                     derive_grade(measured_by_stepstitch=True),
                     # The commits are the caller's claim about WHICH code was under test
                     # (validated 40-hex); the measurement itself stays StepStitch's own.
                     req.base_commit, req.fixed_commit, _actor_name(admin),
                     green["runs"], green["passed"], held_result,
                     datetime.now(timezone.utc)),
                )

            await audit("stepstitch.verify_fix", _actor_name(admin),
                        {"trace_id": trace_id, "verdict": verdict.verdict,
                         "sha256": digest, "runs": green["runs"],
                         "passed": green["passed"], "held_out": held_result})
            payload = verdict.as_dict()
            payload["status"] = "ok"
            payload["confidence"] = {"runs": green["runs"], "passed": green["passed"],
                                     "unanimous": green["unanimous"]}
            # What the held-out test said, never what it is.
            payload["held_out"] = held_result
            if red_runs is not None:
                payload["red_confidence"] = {"runs": red_runs, "failed": red_failures}
            return payload

    # --- Agent connections (named, scoped tokens) -------------------------------------
    # Auth-mode-agnostic: a registered agent's `ssa_` token is scope-checked here in BOTH
    # shared-token and OIDC modes. An allowed request is stamped onto request.state and
    # satisfies the admin dependency via the wrapper at the top of this function; a
    # disallowed one is refused 403. The operator's own auth never changes, and the
    # middleware never stamps anything outside the service prefix.
    @app.middleware("http")
    async def _enforce_agent_scope(request, call_next):
        path = request.url.path
        if path.startswith(_SERVICE_PREFIX):
            token = _bearer(request.headers.get("authorization"))
            if (token and token.startswith("ssa_")
                    and token != admin_token and token != ingest_token):
                agent = await resolve_agent(fetchone, token)
                if agent is not None:
                    if scope_allows(agent["scope"], request.method, path):
                        request.state.agent = agent
                        await audit("stepstitch.agent_access", agent["name"], {
                            "agent_id": agent["id"], "scope": agent["scope"],
                            "method": request.method, "path": path,
                        })
                        await _note_agent_use(str(agent["id"]))
                        response = await call_next(request)
                        return await _guard_agent_response(agent, path, response)
                    else:
                        await audit("stepstitch.agent_denied", agent["name"], {
                            "agent_id": agent["id"], "scope": agent["scope"],
                            "method": request.method, "path": path,
                        })
                        return JSONResponse(
                            status_code=403,
                            content={"detail": (
                                f"agent scope '{agent['scope']}' is not permitted to "
                                f"access {request.method} {path}"
                            )},
                        )
        return await call_next(request)

    # When each agent's last use was last written from this process. The statement itself
    # also refuses to write more than once a minute per agent (across workers); this saves
    # the round trip on the requests in between.
    last_use_written: dict = {}

    async def _note_agent_use(agent_id: str) -> None:
        """Keep the agent's ``last_used_at`` true to within a minute. Best effort: a failed
        write is logged and never fails the agent's request."""
        now = clock() if clock is not None else datetime.now(timezone.utc)
        written = last_use_written.get(agent_id)
        if written is not None and now - written < LAST_USED_EVERY:
            return
        last_use_written[agent_id] = now
        try:
            await record_agent_use(execute, agent_id, now)
        except Exception as exc:
            from stepstitch_service.router import is_older_schema
            if is_older_schema(exc):
                logger.debug("stepstitch: agents table has no last_used_at yet",
                             exc_info=True)
            else:
                logger.warning("stepstitch: could not record agent use", exc_info=True)

    async def _guard_agent_response(agent: dict, path: str, response: Any) -> Any:
        """The egress boundary for agent tokens: every JSON body an agent receives passes
        ``guard_outbound`` on its way out. Ingest scrubbing decides what is stored; this
        decides what is sent — and it covers rows stored before today's detectors, text
        assembled after ingest, and anything a future endpoint forgets."""
        if not (response.headers.get("content-type") or "").startswith("application/json"):
            return response
        body = b"".join([chunk async for chunk in response.body_iterator])
        headers = {k: v for k, v in response.headers.items()
                   if k.lower() not in ("content-length", "content-type")}
        try:
            doc = json.loads(body)
        except ValueError:
            return Response(body, status_code=response.status_code, headers=headers,
                            media_type="application/json")
        mode = SCAN if _SIGNED_PATH.search(path) else REDACT
        guarded, report = guard_outbound(doc, mode=mode)
        if report["kinds"]:
            await audit("stepstitch.egress_redaction", agent["name"], {
                "agent_id": agent["id"], "path": path, "mode": mode,
                "kinds": report["kinds"], "fields": report["fields"],
            })
        if mode == SCAN:
            headers["X-StepStitch-Egress"] = (
                "scan; " + ",".join(f"{k}:{n}" for k, n in sorted(report["kinds"].items()))
                if report["kinds"] else "scan; clean")
            # The original bytes, not a re-serialization: a signed document goes out
            # exactly as it was signed.
            return Response(body, status_code=response.status_code, headers=headers,
                            media_type="application/json")
        if report["instruction_like_fields"]:
            # A forged report aimed at the agent reading it. Counted for the operator, who
            # is the one who has to see it; the text itself goes out unedited as evidence.
            await audit("stepstitch.egress_instruction_like", agent["name"], {
                "agent_id": agent["id"], "path": path,
                "fields": report["instruction_like_fields"],
            })
        if isinstance(guarded, dict):
            guarded["_egress"] = report
            guarded["_provenance"] = UNTRUSTED_CONTENT_NOTICE
        return JSONResponse(guarded, status_code=response.status_code, headers=headers)

    @app.post("/admin/agents")
    async def create_agent(req: AgentRegistration,
                           admin: Any = Depends(require_admin)) -> dict:
        # A link written by the CI token is allowed by its agent NAME (the verification's
        # verified_by), so two active agents may not share one: the second could otherwise
        # link traces only the first verified.
        if (req.name or "").strip() and await fetchone(
                "SELECT id FROM stepstitch_agents WHERE name = ? AND revoked = ?",
                (req.name.strip(), False)):
            raise HTTPException(
                status_code=409,
                detail="an active agent already has this name; revoke it or choose another")
        try:
            agent_id, token = await register_agent(
                execute, name=req.name, scope=req.scope, actor=_actor_name(admin),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await audit("stepstitch.agent_register", _actor_name(admin),
                    {"agent_id": agent_id, "scope": req.scope})
        return {
            "status": "ok", "id": agent_id, "name": req.name.strip(),
            "scope": req.scope, "token": token,
            "note": "Copy this token now — it is shown only once and stored only as a hash.",
        }

    @app.get("/admin/agents")
    async def get_agents(admin: Any = Depends(require_admin)) -> dict:
        # Each agent's ``last_used`` is stored on its own row (``last_used_at``, written on
        # use at most once a minute), so one busy agent never pushes another's out of view.
        # The audit log keeps every access as before.
        agents = await list_agents(fetchall)
        return {"status": "ok", "agents": agents}

    @app.post("/admin/agents/{agent_id}/revoke")
    async def revoke(agent_id: str, admin: Any = Depends(require_admin)) -> dict:
        await revoke_agent(execute, agent_id)
        await audit("stepstitch.agent_revoke", _actor_name(admin), {"agent_id": agent_id})
        return {"status": "ok", "id": agent_id, "revoked": True}

    return app
