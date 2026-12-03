"""The demo bank ASGI app. The transfer logic is loaded fresh from the repo on every request."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route


def _load_transfer(root: Path) -> ModuleType:
    path = root / "transfer.py"
    spec = importlib.util.spec_from_file_location("demo_bank_transfer", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("transfer.py could not be loaded")
    module = importlib.util.module_from_spec(spec)
    # Compile from source so no stale bytecode survives a commit or a reset.
    code = compile(path.read_bytes(), str(path), "exec")
    exec(code, module.__dict__)
    return module


def create_bank_app(root: Path) -> Any:
    root = Path(root)

    async def page(request: Request) -> Response:
        return FileResponse(root / "index.html", media_type="text/html; charset=utf-8")

    async def script(request: Request) -> Response:
        return FileResponse(root / "app.js", media_type="text/javascript; charset=utf-8")

    async def transfer(request: Request) -> Response:
        account_id = request.path_params["id"]
        try:
            body = await request.json()
            amount = float(body["amount"])
        except (ValueError, KeyError, TypeError):
            return JSONResponse({"error": "BAD_REQUEST", "detail": "amount is required"}, 400)
        try:
            result = _load_transfer(root).transfer(account_id, amount)
        except Exception:
            return JSONResponse(
                {"error": "TRANSFER_FAILED", "detail": "settlement ledger unavailable"}, 500
            )
        return JSONResponse(result)

    return Starlette(
        routes=[
            Route("/", page, methods=["GET"]),
            Route("/accounts/{id}/transfer", page, methods=["GET"]),
            Route("/app.js", script, methods=["GET"]),
            Route("/api/accounts/{id}/transfer", transfer, methods=["POST"]),
        ]
    )
