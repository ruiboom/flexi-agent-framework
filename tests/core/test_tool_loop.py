"""End-to-end tool-loop test using a fake chat model.

This validates the graph builder + ToolNode wiring + event translator without
requiring a real Ollama tool-capable model — useful as CI coverage and on
machines that don't have one pulled.
"""
from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool

from flexi_core.config.schemas import (
    AgentSpec,
    ModelSpec,
    WorkflowFile,
    WorkflowMetadata,
    WorkflowSpec,
)
from flexi_core.graph.builder import build_graph
from flexi_core.graph.state import FlexiState
from flexi_core.runtime.stream import translate_events
from flexi_core.tools.registry import ToolContext


class FakeToolCallingLLM(BaseChatModel):
    """A deterministic chat model.

    Call 1: returns AIMessage with a single tool_call to ``filesystem_write``.
    Call 2: returns AIMessage("done") with no tool_calls so the loop exits.
    """

    call_count: int = 0

    @property
    def _llm_type(self) -> str:
        return "fake-tool-caller"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Runnable:  # noqa: ARG002
        return self

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self.call_count == 0:
            self.call_count += 1
            ai = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "filesystem_write",
                        "args": {"path": "answer.md", "content": "# hi\n"},
                        "id": "call_1",
                    }
                ],
            )
        else:
            ai = AIMessage(content="done")
        return ChatResult(generations=[ChatGeneration(message=ai)])

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=""))])


def _build_workflow_with_tool() -> WorkflowFile:
    return WorkflowFile(
        metadata=WorkflowMetadata(name="test-fs-write"),
        spec=WorkflowSpec(
            agents=[
                AgentSpec(
                    name="writer",
                    model=ModelSpec(provider="ollama", name="fake"),
                    systemPrompt="Always call filesystem_write.",
                    tools=["filesystem_write"],
                )
            ],
            entry="writer",
            edges=[],
        ),
    )


@pytest.mark.asyncio
async def test_full_tool_loop_with_fake_llm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    workspace = tmp_path / "ws"
    workflow = _build_workflow_with_tool()
    fake = FakeToolCallingLLM()
    monkeypatch.setattr("flexi_core.graph.builder.build_chat_model", lambda spec: fake)

    ctx = ToolContext(run_id="t1", workspace_dir=workspace)
    graph = build_graph(workflow, tool_context=ctx)

    final_state: FlexiState | None = None
    config = {"configurable": {"thread_id": "t1"}}
    raw_events: list[dict] = []
    async for ev in graph.astream_events(
        {"task": "save it", "messages": []}, config=config, version="v2"
    ):
        raw_events.append(ev)
        if ev.get("event") == "on_chain_end" and (ev.get("metadata") or {}).get("langgraph_node") is None:
            final_state = ev.get("data", {}).get("output")

    # The tool was actually invoked: the file should now exist on disk.
    assert (workspace / "answer.md").exists()
    assert (workspace / "answer.md").read_text() == "# hi\n"

    # The state's final messages should include the tool's ToolMessage and a follow-up AIMessage.
    assert final_state is not None
    msgs = final_state.get("messages", [])
    kinds = [type(m).__name__ for m in msgs]
    assert "AIMessage" in kinds
    assert "ToolMessage" in kinds

    # And the tool message should report the write.
    tm = next(m for m in msgs if isinstance(m, ToolMessage))
    assert "wrote" in str(tm.content).lower()


@pytest.mark.asyncio
async def test_translator_emits_tool_events_for_fake_llm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    workspace = tmp_path / "ws"
    workflow = _build_workflow_with_tool()
    fake = FakeToolCallingLLM()
    monkeypatch.setattr("flexi_core.graph.builder.build_chat_model", lambda spec: fake)

    ctx = ToolContext(run_id="t2", workspace_dir=workspace)
    graph = build_graph(workflow, tool_context=ctx)

    config = {"configurable": {"thread_id": "t2"}}
    raw = graph.astream_events({"task": "go", "messages": []}, config=config, version="v2")

    kinds: list[str] = []
    async for fe in translate_events(raw, run_id="r", agent_names={"writer"}):
        kinds.append(fe.kind)

    assert "agent.entered" in kinds
    assert "tool.call.started" in kinds
    assert "tool.call.completed" in kinds
    assert "agent.exited" in kinds
