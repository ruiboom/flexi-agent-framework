"""MCP server CRUD + status endpoints."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from flexi_core.persistence import (
    delete_mcp_server,
    get_mcp_server,
    list_mcp_servers,
    upsert_mcp_server,
)
from flexi_core.runtime import FlexiEngine

from flexi_api.deps import get_engine, get_settings_dep
from flexi_api.settings import Settings

router = APIRouter()


class MCPServerBody(BaseModel):
    name: str
    transport: Literal["stdio", "sse", "streamable_http"] = "stdio"
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    url: str | None = None
    env: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True
    description: str | None = None


class MCPServerOut(BaseModel):
    name: str
    transport: str
    command: str | None
    args: list[str]
    url: str | None
    env: dict[str, str]
    enabled: bool
    description: str | None
    status: str = "unloaded"
    error: str | None = None
    tool_count: int = 0
    tools: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str
    updated_at: str


def _attach_status(record, engine: FlexiEngine) -> MCPServerOut:
    st = engine.mcp_manager.server_status(record.name)
    return MCPServerOut(
        name=record.name,
        transport=record.transport,
        command=record.command,
        args=record.args,
        url=record.url,
        env=record.env,
        enabled=record.enabled,
        description=record.description,
        status=st.state,
        error=st.error,
        tool_count=st.tool_count,
        tools=st.tools,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.get("/mcp/servers", response_model=list[MCPServerOut])
async def list_servers(
    engine: FlexiEngine = Depends(get_engine),
    settings: Settings = Depends(get_settings_dep),
):
    records = await list_mcp_servers(settings.DB_PATH)
    return [_attach_status(r, engine) for r in records]


@router.post("/mcp/servers", response_model=MCPServerOut, status_code=201)
async def create_server(
    body: MCPServerBody,
    engine: FlexiEngine = Depends(get_engine),
    settings: Settings = Depends(get_settings_dep),
):
    if not body.name or not body.name.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(400, "name must be alphanumeric (with - or _)")
    if body.transport == "stdio" and not body.command:
        raise HTTPException(400, "stdio transport requires `command`")
    if body.transport in ("sse", "streamable_http") and not body.url:
        raise HTTPException(400, f"{body.transport} transport requires `url`")
    existing = await get_mcp_server(settings.DB_PATH, body.name)
    if existing is not None:
        raise HTTPException(409, f"server '{body.name}' already exists; use PUT to update")
    record = await upsert_mcp_server(
        settings.DB_PATH,
        name=body.name,
        transport=body.transport,
        command=body.command,
        args=body.args,
        url=body.url,
        env=body.env,
        enabled=body.enabled,
        description=body.description,
    )
    await engine._reload_mcp()
    refreshed = await get_mcp_server(settings.DB_PATH, body.name)
    return _attach_status(refreshed or record, engine)


@router.put("/mcp/servers/{name}", response_model=MCPServerOut)
async def update_server(
    name: str,
    body: MCPServerBody,
    engine: FlexiEngine = Depends(get_engine),
    settings: Settings = Depends(get_settings_dep),
):
    if body.name != name:
        raise HTTPException(400, "renaming via PUT is not supported")
    if body.transport == "stdio" and not body.command:
        raise HTTPException(400, "stdio transport requires `command`")
    if body.transport in ("sse", "streamable_http") and not body.url:
        raise HTTPException(400, f"{body.transport} transport requires `url`")
    existing = await get_mcp_server(settings.DB_PATH, name)
    if existing is None:
        raise HTTPException(404, f"server '{name}' not found")
    record = await upsert_mcp_server(
        settings.DB_PATH,
        name=body.name,
        transport=body.transport,
        command=body.command,
        args=body.args,
        url=body.url,
        env=body.env,
        enabled=body.enabled,
        description=body.description,
    )
    await engine._reload_mcp()
    return _attach_status(record, engine)


@router.delete("/mcp/servers/{name}", status_code=204)
async def remove_server(
    name: str,
    engine: FlexiEngine = Depends(get_engine),
    settings: Settings = Depends(get_settings_dep),
):
    ok = await delete_mcp_server(settings.DB_PATH, name)
    if not ok:
        raise HTTPException(404, f"server '{name}' not found")
    await engine._reload_mcp()
    return None


@router.post("/mcp/servers/{name}/refresh", response_model=MCPServerOut)
async def refresh_server(
    name: str,
    engine: FlexiEngine = Depends(get_engine),
    settings: Settings = Depends(get_settings_dep),
):
    record = await get_mcp_server(settings.DB_PATH, name)
    if record is None:
        raise HTTPException(404, f"server '{name}' not found")
    await engine.mcp_manager.refresh_one(name)
    return _attach_status(record, engine)
