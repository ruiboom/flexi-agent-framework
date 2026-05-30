"""Sandboxed filesystem tools.

All paths are interpreted relative to ``ctx.workspace_dir`` (one directory per
run). Resolution is validated to ensure no `..` escape.
"""
from __future__ import annotations

from pathlib import Path

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from flexi_core.tools.registry import ToolContext, register_tool

MAX_BYTES = 200_000  # 200 KB cap on read/write to keep prompts and runs tidy


def _resolve_inside(ctx: ToolContext, path: str) -> Path:
    workspace = ctx.workspace_dir.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    target = (workspace / path).resolve()
    try:
        target.relative_to(workspace)
    except ValueError as e:
        raise ValueError(f"path '{path}' escapes the workspace sandbox") from e
    return target


class _ReadArgs(BaseModel):
    path: str = Field(..., description="Path relative to the workspace root.")


class _WriteArgs(BaseModel):
    path: str = Field(..., description="Path relative to the workspace root.")
    content: str = Field(..., description="UTF-8 text to write. Overwrites any existing file.")


class _ListArgs(BaseModel):
    path: str = Field("", description="Directory path relative to workspace. Empty = workspace root.")


@register_tool("filesystem_read")
def _factory_read(ctx: ToolContext) -> StructuredTool:
    def filesystem_read(path: str) -> str:
        """Read a UTF-8 text file from the workspace."""
        target = _resolve_inside(ctx, path)
        if not target.exists():
            raise FileNotFoundError(f"file not found: {path}")
        if not target.is_file():
            raise IsADirectoryError(f"not a file: {path}")
        data = target.read_bytes()
        if len(data) > MAX_BYTES:
            data = data[:MAX_BYTES]
            return data.decode("utf-8", errors="replace") + f"\n\n[...truncated at {MAX_BYTES} bytes]"
        return data.decode("utf-8", errors="replace")

    return StructuredTool.from_function(
        func=filesystem_read,
        name="filesystem_read",
        description="Read a UTF-8 text file from the workspace sandbox.",
        args_schema=_ReadArgs,
    )


@register_tool("filesystem_write")
def _factory_write(ctx: ToolContext) -> StructuredTool:
    def filesystem_write(path: str, content: str) -> str:
        """Write UTF-8 text to a file in the workspace, overwriting if it exists."""
        if len(content.encode("utf-8")) > MAX_BYTES:
            raise ValueError(f"content exceeds {MAX_BYTES}-byte cap")
        target = _resolve_inside(ctx, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"wrote {len(content)} chars to {path}"

    return StructuredTool.from_function(
        func=filesystem_write,
        name="filesystem_write",
        description="Write UTF-8 text to a file in the workspace sandbox (overwrites).",
        args_schema=_WriteArgs,
    )


@register_tool("filesystem_list")
def _factory_list(ctx: ToolContext) -> StructuredTool:
    def filesystem_list(path: str = "") -> str:
        """List files and directories under a workspace path."""
        target = _resolve_inside(ctx, path) if path else ctx.workspace_dir.resolve()
        target.mkdir(parents=True, exist_ok=True)
        if not target.is_dir():
            raise NotADirectoryError(f"not a directory: {path}")
        entries = []
        for child in sorted(target.iterdir()):
            kind = "d" if child.is_dir() else "f"
            size = child.stat().st_size if child.is_file() else 0
            entries.append(f"{kind} {size:>10} {child.name}")
        return "\n".join(entries) if entries else "(empty)"

    return StructuredTool.from_function(
        func=filesystem_list,
        name="filesystem_list",
        description="List files and directories under a workspace path.",
        args_schema=_ListArgs,
    )
