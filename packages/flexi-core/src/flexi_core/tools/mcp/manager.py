"""MCP (Model Context Protocol) server manager.

Wraps `langchain_mcp_adapters.client.MultiServerMCPClient` so the framework can:
  - register MCP servers (stdio or SSE) with persisted config
  - fetch each server's tools and namespace them as `mcp.{server}.{tool}`
  - hand a sync resolver to the rest of the engine via ToolContext

Each configured server is loaded once on engine startup; tool caches are
refreshed when the configuration changes.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Literal

from langchain_core.tools import BaseTool
from pydantic import BaseModel, ConfigDict, Field

from flexi_core.utils.logging import get_logger

log = get_logger(__name__)


class MCPServerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    transport: Literal["stdio", "sse", "streamable_http"] = "stdio"
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    url: str | None = None
    env: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True
    description: str | None = None


@dataclass
class MCPServerStatus:
    name: str
    enabled: bool
    state: Literal["unloaded", "ready", "error", "disabled"]
    error: str | None = None
    tool_count: int = 0
    tools: list[dict[str, Any]] = field(default_factory=list)


class MCPManager:
    """Owns the in-memory MCP client + tool caches."""

    def __init__(self) -> None:
        self._configs: dict[str, MCPServerConfig] = {}
        self._tools: dict[str, list[BaseTool]] = {}
        self._status: dict[str, MCPServerStatus] = {}
        self._client: Any | None = None
        self._lock = asyncio.Lock()

    # ---- Lifecycle ----

    async def start(self, configs: list[MCPServerConfig]) -> None:
        """Configure and warm up MCP servers. Errors are logged, not raised."""
        async with self._lock:
            self._configs = {c.name: c for c in configs}
            self._client = self._make_client()
        await self._refresh_all()

    async def stop(self) -> None:
        async with self._lock:
            self._configs = {}
            self._client = None
            self._tools.clear()
            self._status.clear()

    async def reconfigure(self, configs: list[MCPServerConfig]) -> None:
        """Replace the entire MCP server set. Refreshes tool caches."""
        async with self._lock:
            self._configs = {c.name: c for c in configs}
            self._client = self._make_client()
            self._tools.clear()
            self._status.clear()
        await self._refresh_all()

    # ---- Tool resolution ----

    def get_tool_sync(self, namespaced_name: str) -> BaseTool | None:
        """Look up a tool by `mcp.{server}.{tool_name}`. Read from cache (no I/O)."""
        if not namespaced_name.startswith("mcp."):
            return None
        parts = namespaced_name.split(".", 2)
        if len(parts) != 3:
            return None
        _, server, tool = parts
        for t in self._tools.get(server, []):
            if t.name == tool:
                return t
        return None

    def server_status(self, name: str) -> MCPServerStatus:
        return self._status.get(
            name,
            MCPServerStatus(name=name, enabled=False, state="unloaded"),
        )

    def all_statuses(self) -> list[MCPServerStatus]:
        return [self._status.get(n, MCPServerStatus(name=n, enabled=False, state="unloaded")) for n in self._configs]

    async def refresh_one(self, name: str) -> MCPServerStatus:
        """Re-fetch tools for a single server."""
        await self._refresh(name)
        return self.server_status(name)

    # ---- Internal ----

    def _make_client(self) -> Any | None:
        connections: dict[str, dict[str, Any]] = {}
        for cfg in self._configs.values():
            if not cfg.enabled:
                continue
            if cfg.transport == "stdio":
                if not cfg.command:
                    log.warning("mcp.skip", server=cfg.name, reason="stdio requires command")
                    continue
                connections[cfg.name] = {
                    "command": cfg.command,
                    "args": list(cfg.args),
                    "transport": "stdio",
                    **({"env": cfg.env} if cfg.env else {}),
                }
            elif cfg.transport in ("sse", "streamable_http"):
                if not cfg.url:
                    log.warning("mcp.skip", server=cfg.name, reason=f"{cfg.transport} requires url")
                    continue
                connections[cfg.name] = {"url": cfg.url, "transport": cfg.transport}
        if not connections:
            return None
        try:
            from langchain_mcp_adapters.client import MultiServerMCPClient
        except ImportError:
            log.warning("mcp.unavailable", reason="langchain-mcp-adapters not installed")
            return None
        return MultiServerMCPClient(connections)

    async def _refresh_all(self) -> None:
        for cfg in list(self._configs.values()):
            await self._refresh(cfg.name)

    async def _refresh(self, name: str) -> None:
        cfg = self._configs.get(name)
        if cfg is None:
            return
        if not cfg.enabled:
            self._status[name] = MCPServerStatus(name=name, enabled=False, state="disabled")
            self._tools.pop(name, None)
            return
        if self._client is None:
            self._status[name] = MCPServerStatus(name=name, enabled=True, state="error", error="no client")
            return
        try:
            tools = await self._client.get_tools(server_name=name)
        except Exception as e:  # noqa: BLE001
            log.warning("mcp.refresh_error", server=name, error=str(e))
            self._status[name] = MCPServerStatus(
                name=name, enabled=True, state="error", error=str(e)
            )
            self._tools.pop(name, None)
            return
        self._tools[name] = list(tools)
        self._status[name] = MCPServerStatus(
            name=name,
            enabled=True,
            state="ready",
            tool_count=len(tools),
            tools=[
                {
                    "name": t.name,
                    "namespaced": f"mcp.{name}.{t.name}",
                    "description": (t.description or "").strip(),
                }
                for t in tools
            ],
        )
