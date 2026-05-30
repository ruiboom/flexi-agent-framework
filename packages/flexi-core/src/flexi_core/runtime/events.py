"""Normalized event taxonomy emitted by the engine."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

EventKind = Literal[
    "run.started",
    "run.paused",
    "run.resumed",
    "run.completed",
    "run.error",
    "run.cancelled",
    "run.warming_models",
    "agent.entered",
    "agent.exited",
    "agent.thinking",
    "agent.message",
    "agent.error",
    "tool.call.started",
    "tool.call.completed",
    "tool.call.error",
    "state.updated",
    "human.message.injected",
]


@dataclass
class FlexiEvent:
    event_id: str
    run_id: str
    seq: int
    kind: EventKind
    payload: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
