"""Workflow validation: schema (Pydantic) + cross-references + topology."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from flexi_core.config.schemas import (
    ConditionalEdge,
    StaticEdge,
    WorkflowFile,
)

END_NODE = "__end__"


class ValidationError(ValueError):
    pass


def validate_workflow(workflow: WorkflowFile) -> list[str]:
    """Return human-readable issues. Empty list = OK."""
    issues: list[str] = []
    spec = workflow.spec
    agents = spec.all_agents
    agent_names = [a.name for a in agents]
    name_set = set(agent_names)
    valid_targets = name_set | {END_NODE}

    if len(agent_names) != len(set(agent_names)):
        dupes = sorted({n for n in agent_names if agent_names.count(n) > 1})
        issues.append(f"duplicate agent names: {dupes}")

    if spec.entry not in name_set:
        issues.append(f"entry agent '{spec.entry}' is not defined")

    # Edge endpoints
    for i, edge in enumerate(spec.edges):
        if isinstance(edge, StaticEdge):
            if edge.from_ not in name_set:
                issues.append(f"edge[{i}] from='{edge.from_}' is not a defined agent")
            if edge.to not in valid_targets:
                issues.append(f"edge[{i}] to='{edge.to}' is not a defined agent or '{END_NODE}'")
        elif isinstance(edge, ConditionalEdge):
            if edge.from_ not in name_set:
                issues.append(f"edge[{i}] from='{edge.from_}' is not a defined agent")
            if edge.conditional.then not in valid_targets:
                issues.append(
                    f"edge[{i}] conditional.then='{edge.conditional.then}' is invalid"
                )
            if edge.conditional.else_ not in valid_targets:
                issues.append(
                    f"edge[{i}] conditional.else='{edge.conditional.else_}' is invalid"
                )
            if edge.conditional.then == edge.conditional.else_:
                issues.append(
                    f"edge[{i}] conditional.then and conditional.else are the same "
                    f"('{edge.conditional.then}'); the conditional has no effect"
                )

    # Conflicting outgoing edges
    static_from: dict[str, list[str]] = defaultdict(list)
    cond_from: dict[str, ConditionalEdge] = {}
    for edge in spec.edges:
        if isinstance(edge, StaticEdge):
            static_from[edge.from_].append(edge.to)
        elif isinstance(edge, ConditionalEdge):
            if edge.from_ in cond_from:
                issues.append(f"node '{edge.from_}' has multiple conditional edges (only one supported)")
            cond_from[edge.from_] = edge
    for n in cond_from:
        if n in static_from:
            issues.append(f"node '{n}' has both static and conditional outgoing edges")

    # Reachability + termination (only if there are no schema issues yet — otherwise
    # reachability errors would just be noise on top of broken edges).
    if not issues and spec.entry in name_set:
        adj = _build_adj(workflow, name_set)
        reachable = _reach(spec.entry, adj)
        unreachable = name_set - reachable
        if unreachable:
            issues.append(
                f"unreachable agents from entry '{spec.entry}': {sorted(unreachable)}"
            )
        if not _can_reach_end(spec.entry, adj):
            issues.append(
                f"no path from entry '{spec.entry}' to '{END_NODE}'; the workflow may run forever "
                "(consider adding an edge to __end__ or a maxSteps limit)"
            )

    # Tool references must resolve. MCP-prefixed tools are validated at run time
    # (we don't have access to the running MCPManager from here).
    try:
        from flexi_core.tools.registry import available_tools

        known = set(available_tools())
        for agent in agents:
            for t in agent.tools:
                if t.startswith("mcp."):
                    continue
                if t not in known:
                    issues.append(f"agent '{agent.name}' references unknown tool '{t}'")
    except Exception:  # noqa: BLE001
        pass

    return issues


def _build_adj(workflow: WorkflowFile, name_set: set[str]) -> dict[str, set[str]]:
    """Outgoing edges per node. Nodes with no outgoing edges implicitly fall through to END."""
    adj: dict[str, set[str]] = {n: set() for n in name_set}
    has_out: set[str] = set()
    for edge in workflow.spec.edges:
        if isinstance(edge, StaticEdge):
            adj.setdefault(edge.from_, set()).add(edge.to)
            has_out.add(edge.from_)
        elif isinstance(edge, ConditionalEdge):
            adj.setdefault(edge.from_, set()).add(edge.conditional.then)
            adj.setdefault(edge.from_, set()).add(edge.conditional.else_)
            has_out.add(edge.from_)
    for n in name_set - has_out:
        adj[n].add(END_NODE)
    return adj


def _reach(start: str, adj: dict[str, set[str]]) -> set[str]:
    """All nodes reachable from start (ignoring __end__)."""
    seen: set[str] = set()
    stack = [start]
    while stack:
        n = stack.pop()
        if n in seen or n == END_NODE:
            continue
        seen.add(n)
        for m in adj.get(n, ()):
            if m == END_NODE:
                continue
            stack.append(m)
    return seen


def _can_reach_end(start: str, adj: dict[str, set[str]]) -> bool:
    """True if some path from start reaches __end__."""
    seen: set[str] = set()
    stack = [start]
    while stack:
        n = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        for m in adj.get(n, ()):
            if m == END_NODE:
                return True
            stack.append(m)
    return False


def assert_valid(workflow: WorkflowFile) -> None:
    issues = validate_workflow(workflow)
    if issues:
        raise ValidationError("workflow validation failed:\n  - " + "\n  - ".join(issues))


def assertable_only(issues: Iterable[str]) -> list[str]:
    """Filter out warnings (informational) from blocking issues. Phase 5 keeps all blocking."""
    return list(issues)
