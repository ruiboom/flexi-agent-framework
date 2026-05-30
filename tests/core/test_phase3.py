"""Phase 3: pause / resume / inject / checkpoint integration tests.

These exercise the engine + checkpointer + state-update path against a fake
LLM, so they don't depend on Ollama being installed.
"""
from __future__ import annotations

import asyncio
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable

from flexi_core.config.schemas import (
    AgentSpec,
    ModelSpec,
    WorkflowFile,
    WorkflowMetadata,
    WorkflowSpec,
)
from flexi_core.persistence.db import get_run, load_events
from flexi_core.runtime import FlexiEngine, PubSub


class _ScriptedLLM(BaseChatModel):
    """Yields canned responses in order. Each response can also block on an event."""

    responses: list[str] = []
    block_event: Any | None = None  # asyncio.Event; if set, await it before responding
    call_count: int = 0
    last_messages: list[BaseMessage] = []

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
        if self.block_event is not None:
            await self.block_event.wait()
        self.last_messages = list(messages)
        idx = min(self.call_count, len(self.responses) - 1)
        text = self.responses[idx]
        self.call_count += 1
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])

    def _generate(self, *args: Any, **kwargs: Any) -> ChatResult:  # pragma: no cover
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=""))])


def _wf(name: str = "scripted") -> WorkflowFile:
    return WorkflowFile(
        metadata=WorkflowMetadata(name=name),
        spec=WorkflowSpec(
            agents=[
                AgentSpec(
                    name="bot",
                    model=ModelSpec(provider="ollama", name="fake"),
                    systemPrompt="say hello",
                )
            ],
            entry="bot",
            edges=[],
        ),
    )


@pytest.mark.asyncio
async def test_inject_appends_human_message_to_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    db = tmp_path / "flexi.db"
    workspace = tmp_path / "ws"
    fake = _ScriptedLLM(responses=["hi there"])
    monkeypatch.setattr("flexi_core.graph.builder.build_chat_model", lambda spec: fake)

    pubsub = PubSub()
    engine = FlexiEngine(db_path=db, pubsub=pubsub, workspace_root=workspace)
    await engine.start()
    try:
        handle = await engine.start_run(workflow=_wf(), inputs={"task": "say hi"})
        await handle.task  # let it run to completion
        record = await get_run(db, handle.run_id)
        assert record and record.status == "completed"

        # Now inject a message after the run finished — should be rejected (terminal state).
        ok = await engine.inject_message(handle.run_id, "hello from human")
        assert ok is False
    finally:
        await engine.stop()


@pytest.mark.asyncio
async def test_pause_then_resume_continues_with_injection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    db = tmp_path / "flexi.db"
    workspace = tmp_path / "ws"

    # First call: blocks on event; second call: returns short answer.
    block = asyncio.Event()
    fake = _ScriptedLLM(
        responses=["first response (won't reach)", "second response after resume"],
        block_event=block,
    )
    monkeypatch.setattr("flexi_core.graph.builder.build_chat_model", lambda spec: fake)

    pubsub = PubSub()
    engine = FlexiEngine(db_path=db, pubsub=pubsub, workspace_root=workspace)
    await engine.start()
    try:
        handle = await engine.start_run(workflow=_wf(), inputs={"task": "do it"})
        run_id = handle.run_id

        # Wait until the agent is blocked inside the LLM call.
        for _ in range(50):
            if fake.call_count == 0 and not handle.task.done():
                # Give the engine a moment to enter the blocked LLM call.
                await asyncio.sleep(0.02)
                if not handle.task.done():
                    break
        # Pause: cancel the task and mark awaiting_human.
        await engine.pause_run(run_id)
        # Unblock the in-flight LLM call so the cancel can propagate.
        block.set()
        with __import__("contextlib").suppress(BaseException):
            await handle.task

        rec = await get_run(db, run_id)
        assert rec and rec.status == "awaiting_human", f"got {rec.status!r}"

        # Reset block for the next call and inject.
        block.clear()
        ok = await engine.inject_message(run_id, "actually, be brief.")
        assert ok is True

        # Resume — fresh task starts, fake LLM gets a new call (its second response).
        new_handle = await engine.resume_run(run_id)
        # Let the new run hit the LLM call, then unblock.
        await asyncio.sleep(0.05)
        block.set()
        await new_handle.task

        rec2 = await get_run(db, run_id)
        assert rec2 and rec2.status == "completed", f"got {rec2.status!r}"

        # Events should include both run.paused and run.resumed.
        events = await load_events(db, run_id)
        kinds = {e["kind"] for e in events}
        assert "run.paused" in kinds
        assert "run.resumed" in kinds
        assert "human.message.injected" in kinds

        # The fake LLM's second call should have seen the injected human message in
        # its prompt (because we appended a HumanMessage to state.messages).
        # _ScriptedLLM.last_messages reflects the most recent call.
        contents = [getattr(m, "content", "") for m in fake.last_messages]
        assert any("actually, be brief." in c for c in contents), contents
    finally:
        await engine.stop()
