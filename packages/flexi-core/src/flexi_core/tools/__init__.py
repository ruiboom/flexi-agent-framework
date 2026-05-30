"""Tool layer: builtin tools, registry, MCP adapter (Phase 4)."""
from flexi_core.tools.registry import ToolContext, available_tools, register_tool, resolve_tools

# Importing builtin triggers @register_tool side-effects.
from flexi_core.tools import builtin  # noqa: F401

__all__ = ["ToolContext", "available_tools", "register_tool", "resolve_tools"]
