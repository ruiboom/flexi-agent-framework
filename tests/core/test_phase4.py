"""Phase 4: MCP server registry, persistence, and tool resolver."""
from __future__ import annotations

from pathlib import Path

import pytest

from flexi_core.persistence import (
    delete_mcp_server,
    get_mcp_server,
    init_db,
    list_mcp_servers,
    upsert_mcp_server,
)
from flexi_core.tools.mcp.manager import MCPManager, MCPServerConfig
from flexi_core.tools.registry import ToolContext, resolve_tools


@pytest.mark.asyncio
async def test_mcp_server_persistence(tmp_path: Path):
    db = tmp_path / "f.db"
    await init_db(db)

    rec = await upsert_mcp_server(
        db,
        name="fs",
        transport="stdio",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-filesystem", "/tmp"],
        env={"FOO": "bar"},
    )
    assert rec.name == "fs"
    assert rec.args == ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"]
    assert rec.env == {"FOO": "bar"}

    listed = await list_mcp_servers(db)
    assert [s.name for s in listed] == ["fs"]

    one = await get_mcp_server(db, "fs")
    assert one and one.transport == "stdio"

    # update
    rec2 = await upsert_mcp_server(db, name="fs", transport="stdio", command="echo", args=[])
    assert rec2.command == "echo"
    assert rec2.args == []

    ok = await delete_mcp_server(db, "fs")
    assert ok
    assert await list_mcp_servers(db) == []


@pytest.mark.asyncio
async def test_resolve_tools_rejects_mcp_without_manager(tmp_path: Path):
    ctx = ToolContext(run_id="r", workspace_dir=tmp_path, mcp_manager=None)
    with pytest.raises(ValueError, match="MCP"):
        resolve_tools(["mcp.foo.bar"], ctx)


@pytest.mark.asyncio
async def test_resolve_tools_finds_mcp_via_manager_cache(tmp_path: Path):
    from langchain_core.tools import StructuredTool

    mgr = MCPManager()
    fake_tool = StructuredTool.from_function(
        func=lambda x: f"got {x}",
        name="ping",
        description="test ping",
    )
    # Manually populate the manager's cache to simulate a connected server.
    mgr._configs = {"demo": MCPServerConfig(name="demo", transport="stdio", command="x")}
    mgr._tools = {"demo": [fake_tool]}

    ctx = ToolContext(run_id="r", workspace_dir=tmp_path, mcp_manager=mgr)
    tools = resolve_tools(["mcp.demo.ping"], ctx)
    assert len(tools) == 1
    assert tools[0].name == "ping"

    # Unknown MCP tool -> ValueError.
    with pytest.raises(ValueError, match="unknown MCP tool"):
        resolve_tools(["mcp.demo.missing"], ctx)


@pytest.mark.asyncio
async def test_manager_status_for_disabled_server():
    mgr = MCPManager()
    cfg = MCPServerConfig(name="x", transport="stdio", command="echo", enabled=False)
    await mgr.reconfigure([cfg])
    st = mgr.server_status("x")
    assert st.state == "disabled"


@pytest.mark.asyncio
async def test_manager_skips_invalid_stdio_config():
    """Server without command shouldn't crash; just gets logged + skipped."""
    mgr = MCPManager()
    cfg = MCPServerConfig(name="bad", transport="stdio", command=None)
    await mgr.reconfigure([cfg])
    # No tools, status reflects the lack of client.
    st = mgr.server_status("bad")
    assert st.state in ("error", "unloaded")
