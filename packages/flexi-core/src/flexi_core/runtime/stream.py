"""Translate raw LangGraph astream_events into FlexiEvents.

LangGraph emits events at every nesting level (outer graph → agent sub-graph →
inner llm node), so we can't just trust ``metadata.langgraph_node`` to know
which *outer* agent owns an event — that field reports the immediate parent.
``metadata.langgraph_checkpoint_ns`` carries the pipe-separated full path
("planner:abc|llm:def"), so the OUTER agent is the first segment's prefix.

Phase 2 emits, in addition to Phase 1's set:
  - agent.entered           when control enters an outer-graph agent node
  - agent.exited            when control leaves an outer-graph agent node
  - tool.call.started       on_tool_start
  - tool.call.completed     on_tool_end
  - tool.call.error         on_tool_error
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterable, AsyncIterator
from typing import Any

from flexi_core.runtime.events import FlexiEvent
from flexi_core.utils.ids import new_event_id


def _outer_agent(event: dict[str, Any], agent_names: set[str]) -> str | None:
    """Return the OUTERMOST agent in scope for this event, or None if outside any agent."""
    metadata = event.get("metadata") or {}
    ckpt_ns = metadata.get("langgraph_checkpoint_ns") or ""
    if isinstance(ckpt_ns, str) and ckpt_ns:
        first_seg = ckpt_ns.split("|", 1)[0]
        outer = first_seg.split(":", 1)[0]
        if outer in agent_names:
            return outer
    node = metadata.get("langgraph_node")
    if isinstance(node, str) and node in agent_names:
        return node
    return None


def _stringify(value: Any, cap: int = 5000) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        s = value
    else:
        try:
            s = json.dumps(value, default=str, ensure_ascii=False)
        except Exception:  # noqa: BLE001
            s = str(value)
    if len(s) > cap:
        s = s[:cap] + f"\n[...truncated at {cap} chars]"
    return s


async def translate_events(
    raw_events: AsyncIterable[dict[str, Any]],
    *,
    run_id: str,
    seq_start: int = 0,
    agent_names: set[str] | None = None,
) -> AsyncIterator[FlexiEvent]:
    seq = seq_start
    agent_names = agent_names or set()

    def _emit(kind: str, payload: dict[str, Any]) -> FlexiEvent:
        nonlocal seq
        seq += 1
        return FlexiEvent(
            event_id=new_event_id(),
            run_id=run_id,
            seq=seq,
            kind=kind,  # type: ignore[arg-type]
            payload=payload,
        )

    last_outer: str | None = None

    async for ev in raw_events:
        etype = ev.get("event")
        outer = _outer_agent(ev, agent_names)

        # Surface outer-agent transitions.
        if outer != last_outer:
            if last_outer is not None:
                yield _emit("agent.exited", {"agent": last_outer})
            if outer is not None:
                yield _emit("agent.entered", {"agent": outer})
            last_outer = outer

        agent = outer

        if etype == "on_chat_model_stream":
            chunk = ev.get("data", {}).get("chunk")
            if chunk is None:
                continue
            content = getattr(chunk, "content", None) or ""
            if not content:
                continue
            yield _emit("agent.thinking", {"agent": agent, "delta": content})

        elif etype == "on_chat_model_end":
            output = ev.get("data", {}).get("output")
            content = getattr(output, "content", None) if output is not None else None
            if content:
                usage = getattr(output, "usage_metadata", None) or {}
                yield _emit(
                    "agent.message",
                    {
                        "agent": agent,
                        "content": content,
                        "usage": {
                            "input_tokens": int(usage.get("input_tokens", 0) or 0),
                            "output_tokens": int(usage.get("output_tokens", 0) or 0),
                            "total_tokens": int(usage.get("total_tokens", 0) or 0),
                        }
                        if usage
                        else None,
                    },
                )

        elif etype == "on_tool_start":
            tool_name = ev.get("name") or "(unknown)"
            args = ev.get("data", {}).get("input")
            call_id = str(ev.get("run_id") or "")
            yield _emit(
                "tool.call.started",
                {"agent": agent, "tool": tool_name, "args": args, "call_id": call_id},
            )

        elif etype == "on_tool_end":
            tool_name = ev.get("name") or "(unknown)"
            output = ev.get("data", {}).get("output")
            call_id = str(ev.get("run_id") or "")
            output_str = _stringify(output)
            yield _emit(
                "tool.call.completed",
                {"agent": agent, "tool": tool_name, "result": output_str, "call_id": call_id},
            )

        elif etype in ("on_tool_error", "on_tool_end_with_error"):
            tool_name = ev.get("name") or "(unknown)"
            err = ev.get("data", {}).get("error") or ev.get("data", {}).get("output")
            call_id = str(ev.get("run_id") or "")
            yield _emit(
                "tool.call.error",
                {"agent": agent, "tool": tool_name, "error": _stringify(err), "call_id": call_id},
            )

        elif etype == "on_chat_model_error":
            err = ev.get("data", {}).get("error") or "unknown chat model error"
            yield _emit("agent.error", {"agent": agent, "error": _stringify(err)})

        elif etype == "on_chain_end":
            # Surface state diff at the OUTER agent boundary (the agent's sub-graph completed).
            name = ev.get("name")
            metadata = ev.get("metadata") or {}
            node = metadata.get("langgraph_node")
            # Only emit for the outer-graph chain whose node IS the agent.
            if isinstance(name, str) and name in agent_names and node == name:
                output = ev.get("data", {}).get("output")
                if isinstance(output, dict):
                    yield _emit(
                        "state.updated",
                        {"agent": name, "keys": list(output.keys())},
                    )

    if last_outer is not None:
        yield _emit("agent.exited", {"agent": last_outer})
