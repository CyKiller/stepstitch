#!/usr/bin/env python3
"""Build the machine-readable API reference for the public v1 router.

The document is generated from ``create_stepstitch_router`` itself, mounted the way the host
mounts it (under ``/api``) on a bare FastAPI app. The dependencies are fixed stand-ins and
the configuration is fixed, so the output depends on the code and nothing else: not the
machine, the environment or the day. Nothing is added to any route to make it describe
better (no ``response_model``), so a handler can never lose a response key to this file.
The one addition is auth: the stand-ins carry none, so ``build_openapi`` writes the bearer
scheme, the credential each route asks for and its agent scopes from the real dependencies.

The committed copy is ``docs/api/openapi.json``. ``service/tests/test_api_reference.py``
compares it with a fresh build, and checks that ``docs/api-reference.md`` names every route.
This is a different file from ``copilot/openapi-v2.json``, the 13-path agent contract.

    PYTHONPATH=service python3 scripts/build_api_reference.py          # rewrite the file
    PYTHONPATH=service python3 scripts/build_api_reference.py --check  # exit 1 on drift
"""
from __future__ import annotations

import json
import pathlib
import sys
from typing import Any, Dict, List, Tuple

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "service"))

from fastapi import FastAPI  # noqa: E402
from stepstitch_service import create_stepstitch_router, generate_playwright_test  # noqa: E402

OUT = ROOT / "docs" / "api" / "openapi.json"
MOUNT_PREFIX = "/api"
ROUTER_PREFIX = "/stepstitch/v1"
BASE_PATH = MOUNT_PREFIX + ROUTER_PREFIX
_METHODS = ("get", "post", "put", "patch", "delete")
# The version of the API, which is the ``v1`` in the path. It is not the package version: that
# changes on every release and would make the committed file stale without the API changing.
API_VERSION = "1"


# Fixed stand-ins for the host's three credentials. They take no parameters, so they add
# nothing to the document; their names are how ``route_credentials`` tells them apart.
def ingest_credential() -> str:
    return "ingest-client"


def admin_credential() -> dict:
    return {"user_id": "admin"}


def destructive_credential() -> dict:
    return {"user_id": "admin"}


async def _execute(query: str, params: Tuple[Any, ...] = ()) -> None:
    return None


async def _fetchone(query: str, params: Tuple[Any, ...] = ()) -> None:
    return None


async def _fetchall(query: str, params: Tuple[Any, ...] = ()) -> List[Any]:
    return []


def build_router() -> Any:
    """The v1 router, in a fixed non-local configuration."""
    return create_stepstitch_router(
        get_user_id=ingest_credential,
        require_admin=admin_credential,
        require_destructive=destructive_credential,
        execute=_execute,
        fetchone=_fetchone,
        fetchall=_fetchall,
        generate_playwright_test=generate_playwright_test,
        base_url="https://app.example.test",
        retention_days=30,
    )


def build_app() -> FastAPI:
    """The router on a bare app, mounted under ``/api`` as the host mounts it."""
    app = FastAPI(title="StepStitch API", version=API_VERSION)
    app.include_router(build_router(), prefix=MOUNT_PREFIX)
    return app


def build_openapi() -> Dict[str, Any]:
    """The router's OpenAPI document, with the auth the dependencies stand for added.

    The stand-in credentials take no parameters, so FastAPI sees no auth. Each operation gets
    ``security`` (the one bearer scheme), ``x-stepstitch-credential`` (what the route asks for,
    read from its dependencies) and ``x-stepstitch-agent-scopes`` (the agent scopes the host's
    scope table lets through, empty when an agent token is always refused).
    """
    from stepstitch_service.host.agents import SCOPES, scope_allows

    doc = build_app().openapi()
    doc.setdefault("components", {}).setdefault("securitySchemes", {})["bearerAuth"] = {
        "type": "http",
        "scheme": "bearer",
        "description": (
            "Send Authorization: Bearer <token>. Which token a route takes is in "
            "x-stepstitch-credential: the ingest token, the admin token, or the destructive "
            "admin token. A named agent token (it starts with ssa_) is accepted only on the "
            "routes whose x-stepstitch-agent-scopes list is not empty."),
    }
    credentials = route_credentials()
    for path, item in doc.get("paths", {}).items():
        for method in _METHODS:
            if method not in item:
                continue
            names = credentials.get((method.upper(), path[len(BASE_PATH):]))
            if names is None:
                continue
            op = item[method]
            op["security"] = [{"bearerAuth": []}]
            op["x-stepstitch-credential"] = CREDENTIAL_WORDS[tuple(names)]
            op["x-stepstitch-agent-scopes"] = [
                scope for scope in SCOPES if scope_allows(scope, method, path)]
    return doc


# What each combination of dependencies is called in the document and on the reference page.
CREDENTIAL_WORDS = {
    ("ingest",): "ingest",
    ("admin",): "admin",
    ("destructive",): "destructive admin",
    ("admin", "ingest"): "admin or ingest",
}


def route_credentials() -> Dict[Tuple[str, str], List[str]]:
    """Which credential each route asks for, read from its dependencies.

    Keys are ``(METHOD, path)`` with the ``/api/stepstitch/v1`` prefix removed. Values are
    sorted names from ``ingest``, ``admin`` and ``destructive``. A route that tries two
    credentials in turn (the report status) lists both.
    """
    by_call = {
        ingest_credential: "ingest",
        admin_credential: "admin",
        destructive_credential: "destructive",
    }
    by_name = {"as_admin": "admin", "as_reporter": "ingest"}
    out: Dict[Tuple[str, str], List[str]] = {}
    for route in build_router().routes:
        path = getattr(route, "path", "")
        if not path.startswith(ROUTER_PREFIX):
            continue
        names = set()
        for dep in route.dependant.dependencies:
            kind = by_call.get(dep.call) or by_name.get(dep.name)
            if kind:
                names.add(kind)
        for method in route.methods or ():
            out[(method, path[len(ROUTER_PREFIX):])] = sorted(names)
    return out


def canonical_json(doc: Dict[str, Any]) -> str:
    """Sorted keys, two-space indent, LF, one trailing newline."""
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def operations(doc: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Every ``(METHOD, path)`` in a document, sorted."""
    return sorted(
        (method.upper(), path)
        for path, item in doc.get("paths", {}).items()
        for method in item
        if method in _METHODS
    )


def main(argv: List[str]) -> int:
    text = canonical_json(build_openapi())
    if "--check" in argv:
        current = OUT.read_bytes().decode("utf-8") if OUT.exists() else ""
        if current != text:
            print(f"{OUT.relative_to(ROOT)} is out of date; run scripts/build_api_reference.py")
            return 1
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    doc = json.loads(text)
    print(f"wrote {OUT.relative_to(ROOT)}: {len(doc['paths'])} paths, "
          f"{len(operations(doc))} operations")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
