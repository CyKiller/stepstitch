"""The demo's own Playwright runner folder, its state check and its one-click install.

The demo has to run a browser test on a machine that has never seen StepStitch's repo, so it
keeps its own small Node project: ``~/.stepstitch/runner`` (or ``STEPSTITCH_RUNNER_DIR`` — CI
points that at the repo root, which already has Playwright and Chromium). Nothing is fetched
until someone presses Install, and every command below is a fixed argv run with
``shell=False`` and ``cwd=runner_dir()``.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from ..node_tools import MIN_NODE_MAJOR, npm_argv, npx_argv

# Equal to the root package.json's @playwright/test (a test fails if the two drift).
PLAYWRIGHT_VERSION = "1.65.1"
DOWNLOAD_SIZE = "about 150 MB"

_NPM_TIMEOUT = 600
_BROWSER_TIMEOUT = 900
_install_lock = threading.Lock()


def runner_dir() -> Path:
    override = (os.environ.get("STEPSTITCH_RUNNER_DIR") or "").strip()
    return Path(override) if override else Path.home() / ".stepstitch" / "runner"


def _node_hint(platform: str) -> str:
    extra = {"win32": " (or run winget install OpenJS.NodeJS.LTS)",
             "darwin": " (or run brew install node)"}.get(platform, "")
    return (f"Install Node {MIN_NODE_MAJOR} or newer from https://nodejs.org{extra}, "
            "then press Check again.")


def _node_ok(execute: Callable[..., Any]) -> bool:
    try:
        proc = execute(["node", "--version"], capture_output=True, text=True,
                       timeout=15, shell=False)
    except (OSError, subprocess.SubprocessError):
        return False
    if getattr(proc, "returncode", 1) != 0:
        return False
    found = re.match(r"v?(\d+)", (getattr(proc, "stdout", "") or "").strip())
    return found is not None and int(found.group(1)) >= MIN_NODE_MAJOR


def runner_state(execute: Callable[..., Any] = subprocess.run,
                 cached: bool = False) -> Dict[str, Any]:
    """What is missing, in plain words: ``{"node", "packages", "browser", "detail"}``.

    ``cached=True`` (the endpoint) never waits for the browser probe: it reads the shared
    cache, starts the probe in the background when there is no answer yet, and then also
    reports ``"checking": true`` so the console says so instead of offering an install.
    """
    from ..runner import _browser_identity

    folder = runner_dir()
    node = _node_ok(execute)
    packages = (folder / "node_modules" / "@playwright" / "test" / "package.json").is_file()
    checking = False
    if not (node and packages):
        browser = False
    elif cached:
        from . import host

        checked, found = host._browser_lookup(folder)
        checking = not checked          # a probe that ran and could not tell is NOT checking
        browser = found is True
    else:
        browser = _browser_identity(headless=True, cwd=folder).present is True
    if node and packages and checking:
        return {"node": node, "packages": packages, "browser": False, "checking": True,
                "detail": "Checking for the test browser…"}
    if not node:
        detail = _node_hint(sys.platform)
    elif not packages:
        detail = (f"The test runner is not installed yet. Press Install to fetch it "
                  f"({DOWNLOAD_SIZE}, one time).")
    elif not browser:
        detail = (f"The test browser is not installed yet. Press Install to fetch it "
                  f"({DOWNLOAD_SIZE}, one time).")
    else:
        detail = "The test runner is ready."
    return {"node": node, "packages": packages, "browser": browser, "detail": detail}


_RUNNER_NAME = "stepstitch-runner"


def _write_package_json(folder: Path) -> Optional[str]:
    """Write the runner manifest. Returns a plain error, or None when it is in place.

    A package.json that already declares Playwright is left alone. One this code wrote
    (name ``stepstitch-runner``, ``private``) is rewritten. Anything else is somebody's
    project, and is never overwritten.
    """
    manifest = folder / "package.json"
    if manifest.is_file():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        if not isinstance(data, dict):
            # Valid JSON that is not an object (`[]`, `"x"`, `3`) is still not ours.
            data = None
        if isinstance(data, dict):
            deps = {**(data.get("dependencies") or {}), **(data.get("devDependencies") or {})}
            if "@playwright/test" in deps:
                return None
            if data.get("name") == _RUNNER_NAME and data.get("private") is True:
                pass
            else:
                data = None
        if data is None:
            return (f"The folder {folder} already holds a package.json that StepStitch did "
                    "not write. Point STEPSTITCH_RUNNER_DIR at an empty folder instead.")
    manifest.write_text(json.dumps({
        "name": _RUNNER_NAME, "version": "0.0.0", "private": True,
        "dependencies": {"@playwright/test": PLAYWRIGHT_VERSION},
    }, indent=2) + "\n", encoding="utf-8", newline="\n")
    return None


def install_runner(execute: Callable[..., Any] = subprocess.run) -> Dict[str, Any]:
    """Install the runner (the only network use). Returns the new state, or ``{"error"}``."""
    if not _install_lock.acquire(blocking=False):
        return {"error": "An install is already running. Wait for it to finish."}
    try:
        if not _node_ok(execute):
            return {"error": _node_hint(sys.platform)}
        folder = runner_dir()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            refused = _write_package_json(folder)
        except OSError as exc:
            return {"error": f"The runner folder could not be prepared: {exc.strerror or exc}."}
        if refused:
            return {"error": refused}
        steps = (
            (npm_argv("install", "--no-audit", "--no-fund"), _NPM_TIMEOUT,
             "Installing the test runner failed"),
            (npx_argv("playwright", "install", "chromium"), _BROWSER_TIMEOUT,
             "Installing the test browser failed"),
        )
        for argv, timeout, failure in steps:
            try:
                proc = execute(argv, cwd=str(folder), capture_output=True, text=True,
                               timeout=timeout, shell=False)
            except subprocess.TimeoutExpired:
                return {"error": f"{failure}: it took too long. "
                                 "Check your connection and try again."}
            except (OSError, subprocess.SubprocessError) as exc:
                return {"error": f"{failure}: {exc}."}
            if getattr(proc, "returncode", 1) != 0:
                tail = ((getattr(proc, "stderr", "") or getattr(proc, "stdout", "") or "")
                        .strip()[-300:])
                return {"error": f"{failure}." + (f" {tail}" if tail else "")}
        return runner_state(execute)
    finally:
        _install_lock.release()


def mount_runner_routes(app: Any) -> None:
    """Add the two demo-only endpoints. Called by ``enable_demo``; a normal host never has them."""
    from fastapi import Depends

    require_admin = app.state.require_admin

    @app.get("/admin/demo/runner")
    async def demo_runner_state(admin: Any = Depends(require_admin)) -> dict:
        return await asyncio.to_thread(runner_state, cached=True)

    @app.post("/admin/demo/runner/install")
    async def demo_runner_install(admin: Any = Depends(require_admin)) -> dict:
        # The one network fetch the demo makes, so it leaves an audit entry.
        await app.state.audit("stepstitch.demo_runner_install", app.state.actor_name(admin),
                              {"folder": str(runner_dir())})
        result = await asyncio.to_thread(install_runner)
        if "error" not in result:
            # /admin/status must not keep saying "no browser" for the rest of its 60 s cache.
            from . import host
            host.invalidate_browser_probe(runner_dir())
        return result
