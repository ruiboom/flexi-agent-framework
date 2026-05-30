"""Phase 5: validator (topology), onError, fork-from-checkpoint, warming events."""
from __future__ import annotations

import asyncio
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable

from flexi_core.config import parse_workflow_yaml, validate_workflow
from flexi_core.config.schemas import (
    AgentSpec,
    ConditionalEdge,
    ConditionalSpec,
    ModelSpec,
    StaticEdge,
    WorkflowFile,
    WorkflowMetadata,
    WorkflowSpec,
)
from flexi_core.persistence.db import get_run, list_runs, load_events
from flexi_core.runtime import FlexiEngine, PubSub


def test_validator_flags_unreachable_agent():
    yaml_text = """
apiVersion: flexi/v1
kind: Workflow
metadata: { name: orphan }
spec:
  agents:
    - name: a
      model: { provider: ollama, name: m }
    - name: orphan
      model: { provider: ollama, name: m }
  entry: a
  edges:
    - { from: a, to: __end__ }
"""
    wf = parse_workflow_yaml(yaml_text)
    issues = validate_workflow(wf)
    assert any("unreachable" in i.lower() for i in issues), issues


def test_validator_flags_dead_conditional():
    yaml_text = """
apiVersion: flexi/v1
kind: Workflow
metadata: { name: dead }
spec:
  agents:
    - name: a
      model: { provider: ollama, name: m }
    - name: b
      model: { provider: ollama, name: m }
  entry: a
  edges:
    - from: a
      conditional:
        when: 'true'
        then: b
        else: b
"""
    wf = parse_workflow_yaml(yaml_text)
    issues = validate_workflow(wf)
    assert any("same" in i.lower() for i in issues), issues


def test_validator_flags_no_path_to_end():
    yaml_text = """
apiVersion: flexi/v1
kind: Workflow
metadata: { name: loopy }
spec:
  agents:
    - name: a
      model: { provider: ollama, name: m }
    - name: b
      model: { provider: ollama, name: m }
  entry: a
  edges:
    - { from: a, to: b }
    - { from: b, to: a }
"""
    wf = parse_workflow_yaml(yaml_text)
    issues = validate_workflow(wf)
    assert any("__end__" in i for i in issues), issues


def test_validator_passes_simple_linear():
    wf = WorkflowFile(
        metadata=WorkflowMetadata(name="ok"),
        spec=WorkflowSpec(
            agents=[
                AgentSpec(name="a", model=ModelSpec(provider="ollama", name="m")),
                AgentSpec(name="b", model=ModelSpec(provider="ollama", name="m")),
            ],
            entry="a",
            edges=[StaticEdge(**{"from": "a", "to": "b"})],
        ),
    )
    assert validate_workflow(wf) == []


# ---- onError test ---------------------------------------------------------


class _FailingLLM(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "fail"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Runnable:  # noqa: ARG002
        return self

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise RuntimeError("nope")

    def _generate(self, *args: Any, **kwargs: Any) -> ChatResult:  # pragma: no cover
        raise RuntimeError("nope")


@pytest.mark.asyncio
async def test_on_error_continue_inserts_placeholder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    db = tmp_path / "f.db"
    workspace = tmp_path / "ws"
    monkeypatch.setattr("flexi_core.graph.builder.build_chat_model", lambda spec: _FailingLLM())

    wf = WorkflowFile(
        metadata=WorkflowMetadata(name="resilient"),
        spec=WorkflowSpec(
            agents=[
                AgentSpec(
                    name="bot",
                    model=ModelSpec(provider="ollama", name="x"),
                    onError="continue",
                )
            ],
            entry="bot",
            edges=[],
        ),
    )

    pubsub = PubSub()
    engine = FlexiEngine(db_path=db, pubsub=pubsub, workspace_root=workspace)
    await engine.start()
    try:
        # Disable warming so the test doesn't try to hit Ollama.
        monkeypatch.setattr(
            "flexi_core.runtime.engine.warm_ollama_models",
            lambda *a, **k: asyncio.sleep(0).__class__([]) if False else _empty_async_list(),
        )
        handle = await engine.start_run(workflow=wf, inputs={"task": "hi"})
        await handle.task
        rec = await get_run(db, handle.run_id)
        assert rec.status == "completed"
        # No raised exception even though LLM failed; the placeholder kept the run going.
    finally:
        await engine.stop()


async def _empty_async_list():
    return []


# ---- fork test ------------------------------------------------------------


class _ScriptedLLM(BaseChatModel):
    responses: list[str] = []
    call_count: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Runnable:  # noqa: ARG002
        return self

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        text = self.responses[min(self.call_count, len(self.responses) - 1)]
        self.call_count += 1
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])

    def _generate(self, *args: Any, **kwargs: Any) -> ChatResult:  # pragma: no cover
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=""))])


@pytest.mark.asyncio
async def test_fork_creates_new_run_from_checkpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    db = tmp_path / "f.db"
    workspace = tmp_path / "ws"

    fake = _ScriptedLLM(responses=["alpha", "beta"])
    monkeypatch.setattr("flexi_core.graph.builder.build_chat_model", lambda spec: fake)
    monkeypatch.setattr(
        "flexi_core.runtime.engine.warm_ollama_models",
        lambda *a, **k: _empty_async_list(),
    )

    wf = WorkflowFile(
        metadata=WorkflowMetadata(name="fork-demo"),
        spec=WorkflowSpec(
            agents=[
                AgentSpec(name="a", model=ModelSpec(provider="ollama", name="m")),
                AgentSpec(name="b", model=ModelSpec(provider="ollama", name="m")),
            ],
            entry="a",
            edges=[StaticEdge(**{"from": "a", "to": "b"})],
        ),
    )

    pubsub = PubSub()
    engine = FlexiEngine(db_path=db, pubsub=pubsub, workspace_root=workspace)
    await engine.start()
    try:
        # Run the original to completion.
        handle = await engine.start_run(workflow=wf, inputs={"task": "go"})
        await handle.task
        original_id = handle.run_id

        # Pick the FIRST checkpoint (the start of the workflow).
        from flexi_core.tools.registry import ToolContext
        from flexi_core.graph.builder import build_graph

        ws_dir = workspace / original_id
        ws_dir.mkdir(parents=True, exist_ok=True)
        ctx = ToolContext(run_id=original_id, workspace_dir=ws_dir, mcp_manager=engine.mcp_manager)
        g = build_graph(wf, checkpointer=engine.saver, tool_context=ctx)
        history = []
        async for snap in g.aget_state_history({"configurable": {"thread_id": original_id}}):
            history.append(snap)
        # Pick a mid-run checkpoint (one with `next` non-empty so the fork has work to do).
        mid = next((s for s in history if list(s.next or [])), None)
        assert mid is not None, "expected at least one mid-run checkpoint"
        cid = mid.config["configurable"]["checkpoint_id"]

        # Reset call counter so the fork actually re-invokes the LLM.
        fake.call_count = 0
        fork_handle = await engine.fork_run(original_id, cid)
        await fork_handle.task

        rec = await get_run(db, fork_handle.run_id)
        assert rec.status == "completed"
        assert rec.run_id != original_id

        # Both runs are in the runs table.
        all_runs = await list_runs(db)
        ids = {r.run_id for r in all_runs}
        assert {original_id, fork_handle.run_id} <= ids

        # The fork run has events of its own.
        evs = await load_events(db, fork_handle.run_id)
        assert any(e["kind"] == "run.resumed" for e in evs)
    finally:
        await engine.stop()
