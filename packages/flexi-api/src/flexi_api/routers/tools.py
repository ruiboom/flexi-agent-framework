"""GET /api/tools — list builtin + MCP tools available to agents."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from flexi_core.runtime import FlexiEngine
from flexi_core.tools.registry import available_tools

from flexi_api.deps import get_engine

router = APIRouter()


class ToolInfo(BaseModel):
    name: str
    kind: str  # "builtin" or "mcp"
    description: str | None = None
    server: str | None = None  # for MCP


@router.get("/tools", response_model=list[ToolInfo])
async def list_tools(engine: FlexiEngine = Depends(get_engine)):
    out: list[ToolInfo] = []
    for n in available_tools():
        out.append(ToolInfo(name=n, kind="builtin"))
    # MCP tools (only ready servers)
    for st in engine.mcp_manager.all_statuses():
        if st.state != "ready":
            continue
        for t in st.tools:
            out.append(
                ToolInfo(
                    name=t.get("namespaced") or t.get("name", ""),
                    kind="mcp",
                    description=t.get("description"),
                    server=st.name,
                )
            )
    return out
