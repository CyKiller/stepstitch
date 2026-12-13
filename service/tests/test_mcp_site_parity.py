"""The marketing site's MCP tool list must match the MCP server's.

This test exists because the site got it wrong in two places at once: a comparison table
advertised "8 read-only tools" while the agents section said "twelve", and the real number
was thirteen. Nobody noticed, because nothing connected the claim to the code.

`test_mcp_surface.py` already keeps the MCP server, the OpenAPI pack and the function specs
in step with each other. This extends that boundary one step further out, to the thing a
buyer actually reads. A published capability claim is part of the contract.
"""
import pathlib
import re

import pytest

from stepstitch_service.mcp_server import COPILOT_SAFE_OPERATIONS

_SITE_LIST = (
    pathlib.Path(__file__).resolve().parents[2] / "web" / "src" / "lib" / "mcp-tools.ts"
)


def _site_tools() -> list:
    """Tool names the website advertises, read straight out of the TS source."""
    source = _SITE_LIST.read_text()
    body = source.split("export const MCP_TOOLS = [", 1)[1].split("]", 1)[0]
    return re.findall(r'"([a-z_]+)"', body)


def _server_tools() -> list:
    return [op.tool_name for op in COPILOT_SAFE_OPERATIONS]


@pytest.mark.skipif(not _SITE_LIST.exists(), reason="web/ not present in this checkout")
def test_the_site_advertises_exactly_the_tools_the_server_exposes():
    site, server = _site_tools(), _server_tools()
    assert sorted(site) == sorted(server), (
        "web/src/lib/mcp-tools.ts is out of step with mcp_server.py.\n"
        f"  only on the site:   {sorted(set(site) - set(server))}\n"
        f"  only in the server: {sorted(set(server) - set(site))}"
    )


@pytest.mark.skipif(not _SITE_LIST.exists(), reason="web/ not present in this checkout")
def test_the_advertised_count_is_derived_not_typed():
    """Every place that quotes the number must compute it, or it will drift again."""
    source = _SITE_LIST.read_text()
    assert "MCP_TOOLS.length" in source, "the count must be derived from the list"

    # The agents section quotes the count; it must read it from the list.
    agentic = (_SITE_LIST.parents[1] / "components" / "agentic.tsx").read_text()
    assert "MCP_TOOL_COUNT" in agentic, "agentic.tsx must read the count, not hardcode it"

    # Nowhere else on the site may type a tool count by hand. Scanning every file, not a
    # named list, means a component that is renamed or replaced is still covered.
    typed = re.compile(
        r"\b(\d+|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen)\s+"
        r"(?:read-only\s+|copilot-safe\s+|mcp\s+|agent\s+)*tools\b",
        re.IGNORECASE,
    )
    src = _SITE_LIST.parents[1]
    hits = [
        f"{path.relative_to(src)}: {m.group(0)!r}"
        for path in sorted(src.rglob("*.ts*"))
        for m in typed.finditer(path.read_text(encoding="utf-8"))
    ]
    assert not hits, (
        "a tool count is typed by hand; read MCP_TOOL_COUNT instead:\n" + "\n".join(hits)
    )
