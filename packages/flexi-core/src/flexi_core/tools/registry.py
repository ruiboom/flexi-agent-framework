"""Tool registry — name -> factory(ToolContext) -> BaseTool.

Builtin tools are registered via `@register_tool("name")`; MCP tools are
resolved through the MCPManager hung off ``ToolContext.mcp_manager`` and use
the ``mcp.{server}.{tool}`` naming convention.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from langchain_core.tools import BaseTool

if TYPE_CHECKING:
    from flexi_core.tools.mcp.manager import MCPManager


@dataclass
class ToolContext:
    """Per-run context handed to every tool factory."""

    run_id: str
    workspace_dir: Path
    mcp_manager: "MCPManager | None" = None
    shell_allowlist: frozenset[str] = frozenset()
    shell_timeout_seconds: int = 20


ToolFactory = Callable[[ToolContext], BaseTool]

_REGISTRY: dict[str, ToolFactory] = {}


def register_tool(name: str) -> Callable[[ToolFactory], ToolFactory]:
    def deco(factory: ToolFactory) -> ToolFactory:
        _REGISTRY[name] = factory
        return factory

    return deco


def resolve_tools(names: list[str], ctx: ToolContext) -> list[BaseTool]:
    """Resolve tool names to BaseTool instances. Raises ValueError on unknowns."""
    tools: list[BaseTool] = []
    seen: set[str] = set()
    for n in names:
        if n in seen:
            continue
        seen.add(n)
        if n.startswith("mcp."):
            if ctx.mcp_manager is None:
                raise ValueError(
                    f"agent declared MCP tool '{n}' but no MCP manager is configured on ToolContext"
                )
            tool = ctx.mcp_manager.get_tool_sync(n)
            if tool is None:
                raise ValueError(
                    f"unknown MCP tool '{n}'. The server may be stopped or the tool name "
                    "may be wrong. Use the /mcp page to inspect available tools."
                )
            tools.append(tool)
            continue
        factory = _REGISTRY.get(n)
        if factory is None:
            raise ValueError(f"unknown tool: '{n}'. registered: {sorted(_REGISTRY)}")
        tools.append(factory(ctx))
    return tools


def available_tools() -> list[str]:
    return sorted(_REGISTRY)


def is_known_tool(name: str, mcp_manager: "MCPManager | None" = None) -> bool:
    """True if a tool name resolves either as a builtin OR (with manager) as an MCP tool."""
    if name in _REGISTRY:
        return True
    if name.startswith("mcp.") and mcp_manager is not None:
        return mcp_manager.get_tool_sync(name) is not None
    return False
