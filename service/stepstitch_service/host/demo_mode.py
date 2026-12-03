"""Demo mode wiring: point the demo store at the demo bank, seed one real failure, and
give it a signing key and a proof policy.

Everything goes through the host's own doors. The repro config is validated by the same
``ReproConfig.from_dict`` as ``PUT /admin/config/repro`` (and is written by calling that
route); the failure is ingested by ``POST /api/stepstitch/v1/session``, so the scrubber,
the fingerprint and the compiler all run on it exactly as they would for a real report.
Nothing here opens the user's real store: the app it is handed is the demo app.
"""
from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from stepstitch_service import _ed25519
from stepstitch_service.fixproof import MANDATORY_BINDINGS, POLICY_KEYS
from stepstitch_service.repro_config import ReproConfig

from .signing import load_signing_seed

DEMO_APP_ID = "demo-bank"
DEMO_KEY_ID = "stepstitch-demo"
DEMO_KEY_NAME = "demo-signing.key"
DEMO_POLICY_NAME = "proof-policy.json"
# The demo always ingests under this profile, whatever STEPSTITCH_PROFILE the user exported:
# a strict profile would refuse the demo's own report and leave the guide with no bug.
DEMO_PROFILE = "open-source-default"

# What the local verify-fix route records as ``verified_by``: the admin caller's name
# (host.py ``_actor_name``). A FixProof exported from this console names that identity.
LOCAL_VERIFIER_IDENTITY = "admin"

_API = "/api/stepstitch/v1"

# The bank page: GET /accounts/{id}/transfer, field data-testid=amount, button
# data-testid=send, POST /api/accounts/{id}/transfer answering 500 while buggy. Same
# structural shape the SDK records (templated routes, selectors, no values).
_ROUTE = "/accounts/:id/transfer"
_AMOUNT = "[data-testid=amount]"
_SEND = "[data-testid=send]"
_ENDPOINT = "/api/accounts/:id/transfer"


def demo_repro_config(bank_url: str) -> Dict[str, Any]:
    return {
        "base_url": bank_url,
        "route_params": {"id": "1001"},
        "input_values": {"by_type": {"number": "25.005"}},
    }


def ensure_demo_key(store_dir: Path) -> Path:
    """The demo signing seed (64 hex chars), written once with the same generator as
    ``stepstitch proof keygen``. A valid existing key is never rewritten; an empty or
    invalid file counts as absent. The write is atomic (temp file, then rename), so a
    crash can never leave a half-written key that a policy would trust."""
    path = Path(store_dir) / DEMO_KEY_NAME
    if load_signing_seed(str(path)) is None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.unlink(missing_ok=True)
        _ed25519.write_new_seed(tmp)
        os.replace(tmp, path)
    return path


def write_demo_policy(store_dir: Path, *, public_key_hex: str, key_id: str,
                      fixed_sha: Optional[str]) -> Path:
    """Write ``proof-policy.json`` for ``stepstitch proof verify --policy``.

    Requirements follow web/public/proof-policy.json, with two differences: every
    mandatory binding is required (a local verify-fix records the execution envelope),
    and the verifier identity is the one the local host records. ``expected_head_sha`` is
    null until the fix is applied.
    """
    key = public_key_hex if public_key_hex.startswith("ed25519:") \
        else f"ed25519:{public_key_hex}"
    policy: Dict[str, Any] = {
        "require_grade": "measured",
        "require_pre_red": True,
        "require_post_green": True,
        "require_signature": True,
        "trusted_keys": {key_id: key},
        "require_bindings": list(MANDATORY_BINDINGS),
        "allowed_verifier_kinds": ["measured-by-host"],
        "allowed_verifier_identities": [LOCAL_VERIFIER_IDENTITY],
        "require_privacy": {},
        "expected_head_sha": fixed_sha,
    }
    unknown = set(policy) - POLICY_KEYS
    if unknown:
        raise ValueError(f"demo policy has keys the verifier refuses: {sorted(unknown)}")
    path = Path(store_dir) / DEMO_POLICY_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(policy, indent=2) + "\n", encoding="utf-8")
    return path


def _footsteps() -> list:
    now = datetime.now(timezone.utc).isoformat()
    return [
        {"timestamp": now, "type": "navigation", "route": _ROUTE, "label": "[masked]"},
        {"timestamp": now, "type": "input", "route": _ROUTE, "target": _AMOUNT,
         "label": "[masked]", "metadata": {"interacted": True}},
        {"timestamp": now, "type": "click", "route": _ROUTE, "target": _SEND,
         "label": "[masked]"},
        {"timestamp": now, "type": "api_error", "route": _ROUTE, "label": "[masked]",
         "metadata": {"status": 500, "method": "POST", "endpoint": _ENDPOINT}},
    ]


def _signing_identity(store_dir: Path) -> Tuple[str, str]:
    """(public key hex, key id) of the key demo proofs are signed with: always the demo key.

    A user's own STEPSTITCH_SIGNING_KEY never signs a statement about the toy demo app;
    ``stepstitch start --demo`` replaces it in-process, the same way it replaces
    DATABASE_URL."""
    seed = load_signing_seed(str(ensure_demo_key(store_dir)))
    if seed is None:  # pragma: no cover - ensure_demo_key always leaves a valid key
        raise RuntimeError("the demo signing key could not be created")
    return _ed25519.public_key(seed).hex(), DEMO_KEY_ID


def protect_store_dir(store_dir: Path) -> None:
    """Keep the demo's files out of the user's own git history.

    The demo store can sit inside a user's project (``./.stepstitch/demo``). It holds a git
    repo, a signing key and a policy, none of which belong in their commits, so a
    ``.gitignore`` holding ``*`` goes next to them, and in ``.stepstitch`` itself when the
    store is the default one. An existing ``.gitignore`` is never changed.
    """
    store_dir = Path(store_dir)
    targets = [store_dir]
    if store_dir.parent.name == ".stepstitch":
        targets.append(store_dir.parent)
    for folder in targets:
        folder.mkdir(parents=True, exist_ok=True)
        ignore = folder / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8", newline="\n")


async def _acall(app: Any, method: str, path: str, headers: Dict[str, str],
                 body: Optional[Any] = None) -> Tuple[int, Any]:
    """One in-process ASGI request: no sockets, no httpx (it is not in the ``local``
    extra). Sends a single ``http.request`` and collects the response."""
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    head = {"host": "127.0.0.1", "content-length": str(len(raw))}
    if body is not None:
        head["content-type"] = "application/json"
    head.update({k.lower(): v for k, v in headers.items()})
    query = ""
    if "?" in path:
        path, query = path.split("?", 1)
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": method, "scheme": "http", "path": path, "raw_path": path.encode(),
        "root_path": "", "query_string": query.encode(),
        "headers": [(k.encode("latin-1"), v.encode("latin-1")) for k, v in head.items()],
        "client": ("127.0.0.1", 0), "server": ("127.0.0.1", 80),
    }
    sent = False
    finished = asyncio.Event()
    status = 500
    chunks = []

    async def receive() -> Dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw, "more_body": False}
        # Nothing else arrives. Anything still listening hears a disconnect once the
        # response is complete, so no task is left waiting inside a running server.
        await finished.wait()
        return {"type": "http.disconnect"}

    async def send(message: Dict[str, Any]) -> None:
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                finished.set()

    try:
        await app(scope, receive, send)
    finally:
        finished.set()
    payload = b"".join(chunks)
    try:
        data = json.loads(payload) if payload else None
    except ValueError:
        data = payload.decode("utf-8", "replace")
    if status >= 400:
        raise RuntimeError(f"demo setup: {method} {path} answered {status}: {data}")
    return status, data


def _call(app: Any, method: str, path: str, headers: Dict[str, str],
          body: Optional[Any] = None) -> Tuple[int, Any]:
    """``_acall`` from outside a running event loop (startup)."""
    return asyncio.run(_acall(app, method, path, headers, body))


async def seed_demo_trace(app: Any) -> str:
    """The demo trace's id: the stored one, or a freshly ingested one when there is none.

    The failure goes through the real ingest route, so the scrubber, the fingerprint and
    the compiler run on it exactly as they would for a real report. Start over calls this
    too, so a demo whose report was deleted gets it back.
    """
    admin = {"Authorization": f"Bearer {app.state.local_admin_token}"}
    ingest = {"Authorization": f"Bearer {app.state.local_ingest_token}"}
    _, listing = await _acall(app, "GET", f"{_API}/sessions?limit=200", admin)
    trace_id = next((s["trace_id"] for s in listing["sessions"]
                     if s.get("app_id") == DEMO_APP_ID), None)
    if trace_id is None:
        _, posted = await _acall(app, "POST", f"{_API}/session", ingest, {
            "app_id": DEMO_APP_ID,
            "explanation": "Sending $25.005 from the demo account fails with HTTP 500.",
            "footsteps": _footsteps(),
            "metadata": {"sdk_version": "stepstitch-demo"},
        })
        trace_id = posted["trace_id"]
    return str(trace_id)


def enable_demo(app: Any, *, store_dir: Path, repo_root: Path, bank_url: str) -> dict:
    """Configure the demo console. Idempotent: a second call finds the demo trace by
    ``app_id``, leaves the key and policy alone, and only follows a moved bank port."""
    store_dir = Path(store_dir)
    app.state.demo_store_dir = store_dir
    app.state.demo_repo_root = Path(repo_root)
    if not getattr(app.state, "demo", False):
        # The one demo flag: the run routes read it to use the demo's own runner folder, and
        # the demo-only endpoints are mounted here, so a normal host never has them.
        app.state.demo = True
        from .demo_runner import mount_runner_routes
        mount_runner_routes(app)
        from .demo_actions import mount_action_routes
        mount_action_routes(app)
    admin = {"Authorization": f"Bearer {app.state.local_admin_token}"}
    # The app's lifespan (which owns the db connection) is never entered, so nothing
    # here can close the store out from under the server that serves it next.

    wanted = ReproConfig.from_dict(demo_repro_config(bank_url)).as_dict()
    _, current = _call(app, "GET", "/admin/config/repro", admin)
    if (current or {}).get("config") != wanted:
        _call(app, "PUT", "/admin/config/repro", admin,
              {"config": demo_repro_config(bank_url)})

    trace_id = asyncio.run(seed_demo_trace(app))

    # The policy must name the demo key as it is NOW. A key file that was healed (empty or
    # invalid, so a new one was written) would otherwise leave a stale policy that refuses
    # every proof. Rewrite on a mismatch, keeping the pinned head.
    public_hex, key_id = _signing_identity(store_dir)
    want_keys = {key_id: f"ed25519:{public_hex}"}
    policy_path = store_dir / DEMO_POLICY_NAME
    pinned: Optional[str] = None
    on_disk: Any = None
    try:
        on_disk = json.loads(policy_path.read_text(encoding="utf-8"))
        pinned = on_disk.get("expected_head_sha")
    except (OSError, ValueError, AttributeError):
        on_disk = None
    if not isinstance(on_disk, dict) or on_disk.get("trusted_keys") != want_keys:
        policy_path = write_demo_policy(
            store_dir, public_key_hex=public_hex, key_id=key_id, fixed_sha=pinned)

    return {
        "trace_id": trace_id,
        "bank_url": bank_url,
        "repo_root": repo_root,
        "policy_path": policy_path,
    }
