"""Shared graph state for all workflows.

Phase 1 keeps state minimal. Channels added later (scratchpad, plan, artifacts,
human_messages) will be additive; existing workflows won't need to change.
"""
from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

RunStatus = Literal["pending", "running", "awaiting_human", "completed", "error", "cancelled"]


def _merge_dicts(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    out = dict(a)
    out.update(b)
    return out


class FlexiState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    task: str
    status: RunStatus
    iteration: int
    scratchpad: Annotated[dict[str, Any], _merge_dicts]
    artifacts: Annotated[list[dict[str, Any]], operator.add]
    human_messages: Annotated[list[dict[str, Any]], operator.add]
