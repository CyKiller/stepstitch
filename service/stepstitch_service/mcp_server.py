"""StepStitch MCP server — the universal agentic connector.

StepStitch is a capability *provider*, not an agent *orchestrator*. This module exposes
the **Copilot-safe** operation set (read-only / draft-only, already proven non-destructive
by ``test_copilot_surface.py``) over the Model Context Protocol, so any MCP client —
Microsoft Copilot Studio, OpenAI, Google Vertex/Gemini, LangGraph, AWS Bedrock, Claude —
can consume the same surface without a bespoke adapter.

Design (mirrors ``router.create_stepstitch_router``): this module never imports a host,
an HTTP client, or the MCP SDK at import time. The host injects ``call_route`` — an async
callable that performs the actual authenticated request against the deployed StepStitch
service. That keeps the trust boundary (server-side scrubber), the admin auth, and the
``stepstitch.*`` read-audit centralized in the service; the MCP server is pure protocol
adaptation over the *same* routes the OpenAPI pack advertises.

``COPILOT_SAFE_OPERATIONS`` is the single source of truth shared by three surfaces:
the OpenAPI pack (``copilot/openapi-v2.json``), the live router routes, and these MCP
tools. ``test_mcp_surface.py`` fails if any of the three drift apart or if a destructive
operation ever appears here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple

# The service's own router prefix (the host prepends its mount path, e.g. ``/api``).
SERVICE_PREFIX = "/stepstitch/v1"

# A callable the host injects to perform an authenticated request against the deployed
# StepStitch service: (method, path_under_service_prefix, query_params) -> parsed JSON.
CallRouteFn = Callable[[str, str, Dict[str, Any]], Awaitable[Dict[str, Any]]]


@dataclass(frozen=True)
class ToolParam:
    name: str
    json_type: str
    required: bool = False
    description: str = ""
    # path = substituted into the route template; query = appended as a query parameter.
    location: str = "path"
    default: Any = None
    maximum: Optional[int] = None


@dataclass(frozen=True)
class CopilotSafeOperation:
    """One read-only / draft-only operation, shared across OpenAPI, routes, and MCP."""

    operation_id: str  # must equal the OpenAPI operationId
    tool_name: str  # MCP tool name (snake_case)
    method: str  # "GET" | "POST"
    path: str  # route under SERVICE_PREFIX, e.g. "/session/{trace_id}/summary"
    description: str
    params: Tuple[ToolParam, ...] = field(default_factory=tuple)

    @property
    def is_destructive(self) -> bool:
        # A tool is destructive if it deletes, purges, targets a user's bodies, toggles
        # capture/retention, or reads the raw trace (which carries the free-text
        # ``explanation``). None of those may ever be an MCP tool.
        method = self.method.upper()
        if method in {"DELETE", "PUT", "PATCH"}:
            return True
        lowered = self.path.lower()
        if any(token in lowered for token in (
            "purge", "by-user", "delete", "maintenance", "retention", "deliver",
            "github", "merge",
        )):
            # "deliver"/"github"/"merge" = governed write loops; never agent tools.
            return True
        # The raw single-trace read endpoint is exactly "/session/{trace_id}".
        if self.path == "/session/{trace_id}":
            return True
        return False

    def input_schema(self) -> Dict[str, Any]:
        props: Dict[str, Any] = {}
        required = []
        for p in self.params:
            schema: Dict[str, Any] = {"type": p.json_type}
            if p.description:
                schema["description"] = p.description
            if p.default is not None:
                schema["default"] = p.default
            if p.maximum is not None:
                schema["maximum"] = p.maximum
            props[p.name] = schema
            if p.required:
                required.append(p.name)
        out: Dict[str, Any] = {"type": "object", "properties": props}
        if required:
            out["required"] = required
        return out


_TRACE_ID = ToolParam(
    "trace_id", "string", required=True, location="path",
    description="The StepStitch trace id.",
)

# ---- Single source of truth: the Copilot-safe operation set (mirrors openapi-v2.json) ----
COPILOT_SAFE_OPERATIONS: Tuple[CopilotSafeOperation, ...] = (
    CopilotSafeOperation(
        operation_id="ListRecentTraces",
        tool_name="list_recent_traces",
        method="GET",
        path="/sessions",
        description=("List recent traces (audited). An agent token receives trace ids, "
                     "project and time only — never the reporter's explanation text or "
                     "end-user id."),
        params=(
            ToolParam("project_id", "string", location="query",
                      description="Optional project filter."),
            ToolParam("limit", "integer", location="query", default=50, maximum=200,
                      description="Max traces to return (<=200)."),
        ),
    ),
    CopilotSafeOperation(
        operation_id="GetTraceSummary",
        tool_name="get_trace_summary",
        method="GET",
        path="/session/{trace_id}/summary",
        description="Sanitized, structure-derived summary of a trace (no raw values).",
        params=(_TRACE_ID,),
    ),
    CopilotSafeOperation(
        operation_id="GetReplayabilityScore",
        tool_name="get_replayability_score",
        method="GET",
        path="/session/{trace_id}/replayability",
        description="Reproducibility score, grade (A-F), and warnings.",
        params=(_TRACE_ID,),
    ),
    CopilotSafeOperation(
        operation_id="GetPrivacyPosture",
        tool_name="get_privacy_posture",
        method="GET",
        path="/session/{trace_id}/privacy-posture",
        description="Per-trace scrub report and the never-captured list.",
        params=(_TRACE_ID,),
    ),
    CopilotSafeOperation(
        operation_id="GetDiagnosticSummary",
        tool_name="get_diagnostic_summary",
        method="GET",
        path="/session/{trace_id}/diagnostic-summary",
        description="Sanitized frontend/API diagnostic summary and recommended next step.",
        params=(_TRACE_ID,),
    ),
    CopilotSafeOperation(
        operation_id="GeneratePlaywrightRepro",
        tool_name="generate_playwright_repro",
        method="GET",
        path="/session/{trace_id}/playwright",
        description="Deterministic Playwright reproduction code (text only; never run "
                    "against production).",
        params=(_TRACE_ID,),
    ),
    CopilotSafeOperation(
        operation_id="MatchVerifiedFixes",
        tool_name="match_verified_fixes",
        method="GET",
        path="/session/{trace_id}/similar-fixes",
        description="Match this trace against the verified-fix corpus by structure — surfaces "
                    "'you've fixed this shape before' with the prior fix ref. "
                    "Structural fields only.",
        params=(_TRACE_ID,),
    ),
    CopilotSafeOperation(
        operation_id="GetAttestation",
        tool_name="get_attestation",
        method="GET",
        path="/session/{trace_id}/attestation",
        description="Signed, independently-verifiable evidence bundle (scrub report + "
                    "replayability + verdict + SDK build) with a tamper-evident hash. "
                    "Structural fields only.",
        params=(_TRACE_ID,),
    ),
    CopilotSafeOperation(
        operation_id="GetFragilityMap",
        tool_name="get_fragility_map",
        method="GET",
        path="/session/{trace_id}/fragility",
        description="Per-step fragility ranking (selector brittleness + templated routes), "
                    "worst-first — predicts what will break. Structural fields only.",
        params=(_TRACE_ID,),
    ),
    CopilotSafeOperation(
        operation_id="GenerateMinimalRepro",
        tool_name="generate_minimal_repro",
        method="GET",
        path="/session/{trace_id}/minimal-repro",
        description="The smallest failing path compiled to Playwright (drops unrelated-route "
                    "detours). Structural fields only.",
        params=(_TRACE_ID,),
    ),
    CopilotSafeOperation(
        operation_id="GetAgentPacket",
        tool_name="get_agent_packet",
        method="GET",
        path="/session/{trace_id}/agent-packet",
        description="The Safe Agent Packet: summary + replayability + privacy posture + "
                    "diagnostic + Playwright repro composed into one call. "
                    "Structural fields only; a "
                    "convenience wrapper over five already agent-safe reads, not new capability.",
        params=(_TRACE_ID,),
    ),
    CopilotSafeOperation(
        operation_id="CreateExportPreview",
        tool_name="create_export_preview",
        method="POST",
        path="/session/{trace_id}/export-preview",
        description="Build sanitized ServiceNow + Salesforce + Genesys DRAFTS. Sends nothing.",
        params=(_TRACE_ID,),
    ),
    CopilotSafeOperation(
        operation_id="CreateFinancialServicesExportPreview",
        tool_name="create_fs_export_preview",
        method="POST",
        path="/session/{trace_id}/financial-services-export-preview",
        description="Build the named financial-services support DRAFT pack. Sends nothing.",
        params=(_TRACE_ID,),
    ),
)

_BY_TOOL = {op.tool_name: op for op in COPILOT_SAFE_OPERATIONS}


def assert_no_destructive_operation() -> None:
    """Self-check: the MCP surface must expose no destructive operation. Raises on drift."""
    bad = [op.tool_name for op in COPILOT_SAFE_OPERATIONS if op.is_destructive]
    if bad:
        raise AssertionError(f"destructive MCP operations are forbidden: {bad}")


# Fail fast at import: a destructive tool can never ship.
assert_no_destructive_operation()


def build_tool_definitions() -> list[Dict[str, Any]]:
    """MCP tool descriptors (name / description / inputSchema) for ``list_tools``."""
    return [
        {
            "name": op.tool_name,
            "description": op.description,
            "inputSchema": op.input_schema(),
        }
        for op in COPILOT_SAFE_OPERATIONS
    ]


def build_function_tool_specs() -> list[Dict[str, Any]]:
    """The SAME Copilot-safe operations projected into the OpenAI/JSON-Schema *function
    tool* format, for function-calling models that don't speak MCP (e.g. Hermes, the OpenAI
    tools API, Gemini function calling).

    Drawn from the same ``COPILOT_SAFE_OPERATIONS`` source of truth as the MCP tools and the
    OpenAPI pack — so the three surfaces cannot drift (see ``test_mcp_surface.py``). Still
    read-only / draft-only: a destructive op can never appear here.
    """
    return [
        {
            "type": "function",
            "function": {
                "name": op.tool_name,
                "description": op.description,
                "parameters": op.input_schema(),
            },
        }
        for op in COPILOT_SAFE_OPERATIONS
    ]


# An identifier is one segment of one route. The model supplies it, so it may hold only
# characters that cannot end the segment, climb out of it or start a query. Anything else is
# refused rather than percent-encoded: a proxy may decode ``%2F`` before the service routes.
_PATH_SEGMENT = re.compile(r"[A-Za-z0-9._~:@-]+")


def _path_segment(tool_name: str, name: str, value: Any) -> str:
    text = str(value)
    if not _PATH_SEGMENT.fullmatch(text) or set(text) == {"."}:
        raise ValueError(f"{tool_name}: '{name}' is not a valid identifier")
    return text


async def dispatch_tool(
    tool_name: str,
    arguments: Dict[str, Any],
    call_route: CallRouteFn,
) -> Dict[str, Any]:
    """Translate an MCP tool call into a request against the StepStitch service.

    Path params are substituted into the route template; query params are passed
    through. The actual auth + audit + scrub all happen in the service behind
    ``call_route``. Raises ``KeyError`` for an unknown tool and ``ValueError`` for a
    missing required argument or a path argument that is not a plain identifier.
    """
    op = _BY_TOOL.get(tool_name)
    if op is None:
        raise KeyError(f"unknown StepStitch tool: {tool_name}")

    arguments = arguments or {}
    path = op.path
    query: Dict[str, Any] = {}
    for p in op.params:
        value = arguments.get(p.name, p.default)
        if p.required and value is None:
            raise ValueError(f"{tool_name}: missing required argument '{p.name}'")
        if value is None:
            continue
        if p.location == "path":
            path = path.replace("{" + p.name + "}", _path_segment(tool_name, p.name, value))
        else:
            query[p.name] = value

    result = await call_route(op.method, path, query)
    return _guard_tool_result(op.path, result)


# Signed artifacts are scanned, never edited: a changed byte is a broken signature.
_SIGNED_TOOL_PATH = re.compile(r"/(?:attestation|fixproof)(?:/download)?$")


def _guard_tool_result(route: str, result: Any) -> Any:
    """Every tool result passes the egress guard, whatever token this server holds — its
    reader is a model either way. A report the host already attached (agent-token path) is
    merged with this pass rather than overwritten, so the counts stay the real ones."""
    from .egress import REDACT, SCAN, UNTRUSTED_CONTENT_NOTICE, guard_outbound

    mode = SCAN if _SIGNED_TOOL_PATH.search(route) else REDACT
    prior = result.pop("_egress", None) if isinstance(result, dict) and mode == REDACT else None
    if isinstance(result, dict) and mode == REDACT:
        # The host's own notice, if it attached one; this pass attaches the same one.
        result.pop("_provenance", None)
    guarded, report = guard_outbound(result, mode=mode)
    if mode == SCAN or not isinstance(guarded, dict):
        return guarded
    if isinstance(prior, dict):
        for kind, n in (prior.get("kinds") or {}).items():
            report["kinds"][kind] = report["kinds"].get(kind, 0) + n
        report["fields"] = list(dict.fromkeys(list(prior.get("fields") or [])
                                              + report["fields"]))
        report["instruction_like_fields"] = list(dict.fromkeys(
            list(prior.get("instruction_like_fields") or [])
            + report["instruction_like_fields"]))
    guarded["_egress"] = report
    # Whoever posted the report wrote part of this — and anyone can post one.
    guarded["_provenance"] = UNTRUSTED_CONTENT_NOTICE
    return guarded


def serve_stdio(call_route: CallRouteFn, *, server_name: str = "stepstitch") -> Any:
    """Run the MCP server over stdio, binding the Copilot-safe tools to ``call_route``.

    The MCP SDK is imported lazily so the core service package stays dependency-free
    (install the ``mcp`` extra: ``pip install 'stepstitch-service[mcp]'``). Returns the
    coroutine to await, so a thin CLI entrypoint can ``asyncio.run(serve_stdio(...))``.
    """
    try:
        import mcp.types as types
        from mcp.server import Server
        from mcp.server.stdio import stdio_server
    except ImportError as exc:  # pragma: no cover - exercised only without the extra
        raise ImportError(
            "The MCP server needs the optional 'mcp' dependency. "
            "Install it with: pip install 'stepstitch-service[mcp]'"
        ) from exc

    import json

    # SDK 2.0 renamed the field to snake_case. Ask the model which name it accepts rather
    # than guessing from a version string.
    _schema_field = ("input_schema"
                     if "input_schema" in getattr(types.Tool, "model_fields", {})
                     else "inputSchema")

    def _tools() -> Any:
        return [
            types.Tool(name=d["name"], description=d["description"],
                       **{_schema_field: d["inputSchema"]})
            for d in build_tool_definitions()
        ]

    async def _run_tool(name: str, arguments: Optional[Dict[str, Any]]) -> Any:
        result = await dispatch_tool(name, arguments or {}, call_route)
        return [types.TextContent(type="text", text=json.dumps(result, default=str))]

    server: Any = Server(server_name)

    # The SDK moved the low-level decorators off `Server` in 2.0 (they live on the
    # high-level `MCPServer`, which infers schemas from function signatures — no use to a
    # table of tools with explicit JSON Schema). Both generations are supported here
    # because `mcp>=1.0` resolves to 2.x for anyone installing today, while existing
    # deployments are on 1.x. test_mcp_stdio.py speaks real MCP against whichever is
    # installed, which is how this difference was found at all.
    if hasattr(server, "list_tools"):
        # --- SDK 1.x: decorator registration -------------------------------------------
        server.list_tools()(lambda: _tools_async())

        async def _tools_async():
            return _tools()

        server.call_tool()(_run_tool)

        async def _run_legacy() -> None:
            async with stdio_server() as (read, write):
                await server.run(read, write, server.create_initialization_options())

        return _run_legacy()

    # --- SDK 2.x: explicit request handlers --------------------------------------------
    # 2.x hands the handler (context, validated_params) — in that order.
    async def _handle_list(_context: Any, _params: Any) -> Any:
        return types.ListToolsResult(tools=_tools())

    async def _handle_call(_context: Any, params: Any) -> Any:
        content = await _run_tool(params.name, getattr(params, "arguments", None))
        return types.CallToolResult(content=content)

    server.add_request_handler("tools/list", types.PaginatedRequestParams, _handle_list)
    server.add_request_handler("tools/call", types.CallToolRequestParams, _handle_call)

    async def _run() -> None:
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())

    return _run()
