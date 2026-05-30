"""Compile a WorkflowFile into a LangGraph CompiledStateGraph.

Phase 2: each agent becomes a small ReAct sub-graph (LLM ↔ ToolNode loop). The
outer graph wires sub-graphs as nodes, with static and conditional edges.

The outer graph and every sub-graph share `FlexiState`, so messages and
scratchpad accumulate naturally as control passes from one agent to another.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode

from flexi_core.config.schemas import (
    AgentSpec,
    ConditionalEdge,
    StaticEdge,
    WorkflowFile,
)
from flexi_core.graph.routing import make_router
from flexi_core.graph.state import FlexiState
from flexi_core.llm.ollama import build_chat_model
from flexi_core.tools.registry import ToolContext, resolve_tools

END_NODE = "__end__"


def _resolve_target(name: str) -> str:
    return END if name == END_NODE else name


def _build_agent_subgraph(agent: AgentSpec, ctx: ToolContext):
    """Build a sub-graph for a single agent. Behaves as a ReAct loop if it has tools."""
    tools = resolve_tools(agent.tools, ctx) if agent.tools else []
    llm = build_chat_model(agent.model)
    if tools:
        llm = llm.bind_tools(tools)

    async def llm_node(state: FlexiState, config: RunnableConfig) -> dict[str, Any]:
        prior = list(state.get("messages") or [])
        # "First call" for this agent? If we've never produced an AIMessage tagged with
        # our own name, this is the agent's entry — rebuild the prompt as a clean turn
        # so the LLM has a HumanMessage to respond to. Otherwise (we're inside our own
        # tool-call loop) keep messages flowing so tool_calls and ToolMessages line up.
        has_my_turn = any(
            isinstance(m, AIMessage) and getattr(m, "name", None) == agent.name
            for m in prior
        )

        prompt: list[Any] = []
        if agent.systemPrompt:
            prompt.append(SystemMessage(content=agent.systemPrompt))

        if has_my_turn:
            prompt.extend(prior)
        else:
            task = (state.get("task") or "").strip()
            context_blocks: list[str] = []
            for m in prior:
                if isinstance(m, AIMessage):
                    tag = getattr(m, "name", None) or "previous-agent"
                    context_blocks.append(f"=== {tag} ===\n{m.content}")
                elif isinstance(m, HumanMessage):
                    context_blocks.append(f"=== human ===\n{m.content}")
                elif isinstance(m, ToolMessage):
                    context_blocks.append(f"=== tool ===\n{m.content}")
            if context_blocks:
                body = ""
                if task:
                    body += f"User task: {task}\n\nContext from earlier in this run:\n\n"
                body += "\n\n".join(context_blocks)
                prompt.append(HumanMessage(content=body))
            elif task:
                prompt.append(HumanMessage(content=task))

        try:
            response = await llm.ainvoke(prompt, config=config)
        except Exception as e:  # noqa: BLE001
            if agent.onError == "continue":
                placeholder = AIMessage(
                    content=f"[agent '{agent.name}' failed: {type(e).__name__}: {e}]",
                    name=agent.name,
                )
                # Tag with response_metadata so the translator can surface this as agent.error.
                placeholder.response_metadata = {"flexi_error": str(e)}
                return {"messages": [placeholder]}
            raise
        if not isinstance(response, AIMessage):
            response = AIMessage(content=str(response))
        try:
            response.name = agent.name
        except Exception:  # noqa: BLE001
            pass
        return {"messages": [response]}

    def _has_pending_tool_calls(state: FlexiState) -> str:
        msgs = state.get("messages") or []
        last = msgs[-1] if msgs else None
        if isinstance(last, AIMessage) and getattr(last, "tool_calls", None):
            return "tools"
        return END

    sub = StateGraph(FlexiState)
    sub.add_node("llm", llm_node)
    sub.set_entry_point("llm")

    if tools:
        sub.add_node("tools", ToolNode(tools))
        sub.add_conditional_edges("llm", _has_pending_tool_calls, {"tools": "tools", END: END})
        sub.add_edge("tools", "llm")
    else:
        sub.add_edge("llm", END)

    return sub.compile()


def build_graph(
    workflow: WorkflowFile,
    *,
    checkpointer: BaseCheckpointSaver | None = None,
    tool_context: ToolContext,
):
    spec = workflow.spec
    all_agents = spec.all_agents
    agents_by_name = {a.name: a for a in all_agents}
    if spec.entry not in agents_by_name:
        raise ValueError(f"entry '{spec.entry}' is not a defined agent")

    # ---- compile every agent's sub-graph ----
    sub_graphs: dict[str, Any] = {}
    for agent in all_agents:
        sub_graphs[agent.name] = _build_agent_subgraph(agent, tool_context)

    # ---- assemble outer graph ----
    outer = StateGraph(FlexiState)
    for agent in all_agents:
        outer.add_node(agent.name, sub_graphs[agent.name])

    outer.set_entry_point(spec.entry)

    # Categorize edges by source.
    static_targets: dict[str, list[str]] = defaultdict(list)
    conditional: dict[str, ConditionalEdge] = {}
    for edge in spec.edges:
        if isinstance(edge, StaticEdge):
            static_targets[edge.from_].append(edge.to)
        elif isinstance(edge, ConditionalEdge):
            if edge.from_ in conditional:
                raise ValueError(
                    f"multiple conditional edges from '{edge.from_}' not supported"
                )
            conditional[edge.from_] = edge

    for n in conditional:
        if n in static_targets:
            raise ValueError(f"node '{n}' has both static and conditional outgoing edges")

    # Wire each agent's outgoing edges. Default: dangling node → END.
    for agent in all_agents:
        name = agent.name
        if name in conditional:
            ce = conditional[name]
            then_t = _resolve_target(ce.conditional.then)
            else_t = _resolve_target(ce.conditional.else_)
            # Build the LangGraph branch map — keys are values returned by the
            # router, values are graph-node names.
            branches: dict[str, str] = {then_t: then_t, else_t: else_t}
            outer.add_conditional_edges(name, make_router(ce.conditional), branches)
        elif name in static_targets:
            for tgt in static_targets[name]:
                outer.add_edge(name, _resolve_target(tgt))
        else:
            outer.add_edge(name, END)

    return outer.compile(checkpointer=checkpointer)
