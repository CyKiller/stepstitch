"""The demo's two buttons: apply the fix to the demo bank repo, and put it back.

Both are admin-only and mounted by ``enable_demo`` only, so a normal host (plain Local or
Postgres) never has them. The git work lives in ``demo_bank.repo`` (fixed argv, no shell).
"""
from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from typing import Any, Optional

from .demo_bank.repo import DemoGitMissing, apply_fix, parent_sha, reset_demo_repo
from .demo_mode import DEMO_APP_ID, _signing_identity, seed_demo_trace, write_demo_policy

GIT_MISSING = ("Git is needed to apply the fix. Install it from https://git-scm.com, "
               "then try again.")
APPLY_FAILED = ("Git could not apply the fix in the demo app. Press Start over to put the "
                "demo back, then try again.")
RESET_FAILED = ("Git could not put the demo app back to the start. Stop stepstitch, delete "
                "the demo folder, and run stepstitch start --demo again.")
RESEED_FAILED = ("The demo app went back to the start, but the reported bug could not be put "
                 "back. Press Start over again.")


def _pin_policy(store_dir: Path, sha: Optional[str]) -> None:
    """Rewrite the proof policy for the demo key, pinning the head."""
    public_hex, key_id = _signing_identity(store_dir)
    write_demo_policy(store_dir, public_key_hex=public_hex, key_id=key_id, fixed_sha=sha)


def mount_action_routes(app: Any) -> None:
    from fastapi import Depends, HTTPException

    require_admin = app.state.require_admin

    @app.post("/admin/demo/apply-fix")
    async def demo_apply_fix(admin: Any = Depends(require_admin)) -> dict:
        root = Path(app.state.demo_repo_root)
        try:
            sha, diff = await asyncio.to_thread(apply_fix, root)
            # The buggy commit the fix sits on. verify-fix records it as base_commit, and
            # the demo policy requires that binding, so the console needs it too.
            base = await asyncio.to_thread(parent_sha, root, sha)
        except DemoGitMissing:
            raise HTTPException(status_code=409, detail=GIT_MISSING)
        except (subprocess.CalledProcessError, RuntimeError, OSError):
            raise HTTPException(status_code=409, detail=APPLY_FAILED)
        await asyncio.to_thread(_pin_policy, Path(app.state.demo_store_dir), sha)
        await app.state.audit("stepstitch.demo_apply_fix", app.state.actor_name(admin),
                              {"fixed_commit": sha})
        return {"fixed_commit": sha, "base_commit": base, "diff": diff, "repo": str(root)}

    @app.post("/admin/demo/reset")
    async def demo_reset(admin: Any = Depends(require_admin)) -> dict:
        root = Path(app.state.demo_repo_root)
        try:
            sha = await asyncio.to_thread(reset_demo_repo, root)
        except DemoGitMissing:
            raise HTTPException(status_code=409, detail=GIT_MISSING)
        except (subprocess.CalledProcessError, RuntimeError, OSError):
            raise HTTPException(status_code=409, detail=RESET_FAILED)
        # Only this app's trace in this (demo) store: the routes exist nowhere else.
        # Not atomic: a retry after a failure here finds the same rows and finishes the job.
        try:
            rows = await app.state.fetchall(
                "SELECT id FROM stepstitch_traces WHERE app_id = ?", (DEMO_APP_ID,))
            for (trace_id,) in rows:
                await app.state.execute(
                    "DELETE FROM stepstitch_frozen_repros WHERE trace_id = ?", (trace_id,))
                await app.state.execute(
                    "DELETE FROM stepstitch_verifications WHERE trace_id = ?", (trace_id,))
            await asyncio.to_thread(_pin_policy, Path(app.state.demo_store_dir), None)
            # Start over brings the reported bug back too, if it was deleted since.
            trace = await seed_demo_trace(app)
        except (subprocess.CalledProcessError, RuntimeError, OSError):
            raise HTTPException(status_code=409, detail=RESEED_FAILED)
        await app.state.audit("stepstitch.demo_reset", app.state.actor_name(admin),
                              {"head": sha})
        return {"head": sha, "trace_id": trace}
