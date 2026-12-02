"""The MCP server starts over stdio and its tools answer (Requirement 6.1)."""

import asyncio
import sys

import pytest

from frankenfields.config import DEMO_DIR

pytestmark = pytest.mark.skipif(not (DEMO_DIR / "130182" / "2026" / "meta.json").exists(), reason="no bundled demo run")


async def _session_calls():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=sys.executable, args=["-m", "frankenfields.mcp_server"])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = {t.name for t in (await session.list_tools()).tools}
            report = await session.call_tool("get_report", {"county_code": "130182", "season": 2026})
            parcel = await session.call_tool("explain_parcel", {"county_code": "130182", "parcel_id": 24956, "season": 2026})
            return tools, report, parcel


def test_mcp_tools_over_stdio():
    tools, report, parcel = asyncio.run(_session_calls())
    assert {"list_counties", "run_analysis", "get_report", "explain_parcel", "run_log", "validation_results"} <= tools
    text = "".join(getattr(c, "text", "") for c in report.content)
    assert "Gaocheng City" in text and "Winter wheat" in text
    assert "Winter wheat -> summer maize" in "".join(getattr(c, "text", "") for c in parcel.content)
