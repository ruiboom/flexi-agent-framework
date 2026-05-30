"""Allowlisted shell command tool.

Ships with a conservative default allowlist (read-only utilities). A workflow
can opt into more by setting ``spec.security.shell.additionalAllowlist`` and,
if it needs longer commands, ``spec.security.shell.timeoutSeconds``. The
effective allowlist is the union of the default and the workflow's additions.

Runs inside the run's workspace directory so commands like `ls` or `find`
naturally restrict themselves to the sandbox.
"""
from __future__ import annotations

import asyncio
import shlex

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from flexi_core.tools.registry import ToolContext, register_tool

DEFAULT_ALLOWLIST = {
    "ls", "cat", "head", "tail", "wc", "grep", "find",
    "echo", "pwd", "stat", "file", "tree", "sort", "uniq", "diff",
}
MAX_OUTPUT_BYTES = 50_000


class _ShellArgs(BaseModel):
    command: str = Field(
        ...,
        description=(
            "Shell command line to run inside the run's workspace dir. Only commands "
            "whose first token is in the workflow's effective allowlist (default: "
            "ls, cat, head, tail, wc, grep, find, echo, pwd, stat, file, tree, sort, "
            "uniq, diff; workflows may extend via spec.security.shell) are accepted."
        ),
    )


@register_tool("shell_run")
def _factory(ctx: ToolContext) -> StructuredTool:
    allowlist = DEFAULT_ALLOWLIST | set(ctx.shell_allowlist)
    timeout_seconds = ctx.shell_timeout_seconds

    async def _run(command: str) -> str:
        try:
            tokens = shlex.split(command)
        except ValueError as e:
            return f"shell parse error: {e}"
        if not tokens:
            return "empty command"
        program = tokens[0]
        if program not in allowlist:
            return (
                f"refusing to run '{program}' (not in allowlist). "
                f"allowed: {sorted(allowlist)}"
            )
        ctx.workspace_dir.mkdir(parents=True, exist_ok=True)
        proc = await asyncio.create_subprocess_exec(
            *tokens,
            cwd=str(ctx.workspace_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(), timeout=timeout_seconds
            )
        except asyncio.TimeoutError:
            proc.kill()
            return f"command timed out after {timeout_seconds}s"
        stdout = stdout_b.decode("utf-8", errors="replace")
        stderr = stderr_b.decode("utf-8", errors="replace")
        out = ""
        if stdout:
            out += stdout
        if stderr:
            out += ("\n[stderr]\n" + stderr) if stdout else ("[stderr]\n" + stderr)
        if len(out) > MAX_OUTPUT_BYTES:
            out = out[:MAX_OUTPUT_BYTES] + f"\n[...truncated at {MAX_OUTPUT_BYTES} bytes]"
        if proc.returncode != 0:
            out = f"exit code: {proc.returncode}\n" + out
        return out or "(no output)"

    return StructuredTool.from_function(
        coroutine=_run,
        name="shell_run",
        description=(
            "Run an allowlisted shell command inside the run's workspace dir. "
            "Returns stdout, stderr, and exit code."
        ),
        args_schema=_ShellArgs,
    )
