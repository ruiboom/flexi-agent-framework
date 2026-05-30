"""Safe expression evaluator for conditional edge routing.

Conditional edges look like:

    when: 'state.scratchpad.critic.verdict == "approved"'
    then: __end__
    else: researcher

The expression has access to:
  - `state`        — read-only nested view of FlexiState (dot OR bracket access)
  - `get(path, default=None)` — convenience helper for dotted lookups,
                                 e.g. get("scratchpad.critic.verdict", "")
  - `len`, `True`, `False`, `None` — Python builtins
"""
from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

from simpleeval import SimpleEval

from flexi_core.config.schemas import ConditionalSpec
from flexi_core.utils.logging import get_logger

log = get_logger(__name__)


def _attrify(value: Any) -> Any:
    """Recursively convert dicts to SimpleNamespace so dot-access works."""
    if isinstance(value, dict):
        return SimpleNamespace(**{k: _attrify(v) for k, v in value.items()})
    if isinstance(value, list):
        return [_attrify(x) for x in value]
    return value


def _make_get(state: dict[str, Any]) -> Callable[..., Any]:
    def _get(path: str, default: Any = None) -> Any:
        cur: Any = state
        for part in path.split("."):
            if isinstance(cur, dict):
                cur = cur.get(part, default)
            else:
                cur = getattr(cur, part, default)
            if cur is None:
                return default
        return cur

    return _get


def make_router(cond: ConditionalSpec) -> Callable[[dict[str, Any]], str]:
    """Build a router function suitable for LangGraph add_conditional_edges."""

    def route(state: dict[str, Any]) -> str:
        evaluator = SimpleEval(
            names={
                "state": _attrify(state),
                "true": True,
                "false": False,
                "null": None,
            },
            functions={"get": _make_get(state), "len": len, "any": any, "all": all},
        )
        try:
            result = evaluator.eval(cond.when)
        except Exception as e:  # noqa: BLE001
            log.warning("router.eval_error", expr=cond.when, error=str(e))
            return cond.else_
        return cond.then if bool(result) else cond.else_

    return route
