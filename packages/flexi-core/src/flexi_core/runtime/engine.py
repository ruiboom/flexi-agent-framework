"""Flexi engine: lifecycle for workflow runs.

Lifecycle states:

    pending  -->  warming  -->  running  -->  awaiting_human  -->  warming  -->  running  -->  completed
                                    |              ^                                                |
                                    v              |                                                v
                                cancelled    (resume_run)                                         error

`warming` is entered before the first node executes (and again on resume) so
the first model call doesn't pay a 10-30s cold-start tax. The UI shows a
spinner during this state. Pause vs stop both cancel the asyncio.Task; the
difference is recorded on the RunHandle so the cancellation handler can
finalize correctly.
"""
from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from flexi_core.config.loader import parse_workflow_yaml, serialize_workflow_yaml
from flexi_core.config.schemas import WorkflowFile
from flexi_core.config.validator import assert_valid
from flexi_core.graph.builder import build_graph
from flexi_core.llm.warmup import warm_ollama_models
from flexi_core.persistence.db import (
    get_run,
    init_db,
    list_mcp_servers,
    save_event,
    save_run,
    update_run,
)
from flexi_core.runtime.events import FlexiEvent
from flexi_core.runtime.pubsub import PubSub
from flexi_core.runtime.stream import translate_events
from flexi_core.tools.mcp.manager import MCPManager, MCPServerConfig
from flexi_core.tools.registry import ToolContext
from flexi_core.utils.ids import new_event_id, new_run_id as new_run_id_fn
from flexi_core.utils.logging import get_logger

log = get_logger(__name__)


@dataclass
class RunHandle:
    run_id: str
    task: asyncio.Task[None]
    workflow: WorkflowFile
    pause_requested: bool = False
    stop_requested: bool = False
    seq: int = field(default=0)


class FlexiEngine:
    """Owns the runtime: checkpointer, DB, pubsub, active tasks."""

    def __init__(
        self,
        db_path: str | Path,
        pubsub: PubSub | None = None,
        *,
        workspace_root: str | Path | None = None,
        mcp_manager: MCPManager | None = None,
    ):
        self.db_path = Path(db_path)
        self.workspace_root = (
            Path(workspace_root) if workspace_root else self.db_path.parent / "workspaces"
        )
        self.pubsub = pubsub or PubSub()
        self.mcp_manager = mcp_manager or MCPManager()
        self._saver_cm = None
        self._saver: AsyncSqliteSaver | None = None
        self._handles: dict[str, RunHandle] = {}
        self._graphs: dict[str, Any] = {}
        self._lock = asyncio.Lock()

    @property
    def saver(self) -> AsyncSqliteSaver:
        if self._saver is None:
            raise RuntimeError("FlexiEngine not started; call await engine.start() first")
        return self._saver

    async def start(self) -> None:
        await init_db(self.db_path)
        self._saver_cm = AsyncSqliteSaver.from_conn_string(str(self.db_path))
        self._saver = await self._saver_cm.__aenter__()
        await self._reload_mcp()
        log.info("engine.started", db=str(self.db_path))

    async def _reload_mcp(self) -> None:
        records = await list_mcp_servers(self.db_path)
        configs = [
            MCPServerConfig(
                name=r.name,
                transport=r.transport,  # type: ignore[arg-type]
                command=r.command,
                args=r.args,
                url=r.url,
                env=r.env,
                enabled=r.enabled,
                description=r.description,
            )
            for r in records
        ]
        await self.mcp_manager.reconfigure(configs)

    async def stop(self) -> None:
        for handle in list(self._handles.values()):
            handle.stop_requested = True
            handle.task.cancel()
        for handle in list(self._handles.values()):
            with contextlib.suppress(BaseException):
                await handle.task
        with contextlib.suppress(Exception):
            await self.mcp_manager.stop()
        if self._saver_cm is not None:
            await self._saver_cm.__aexit__(None, None, None)
        self._saver_cm = None
        self._saver = None
        log.info("engine.stopped")

    # ---- run lifecycle ----

    async def start_run(
        self,
        *,
        workflow: WorkflowFile,
        inputs: dict[str, Any],
    ) -> RunHandle:
        assert_valid(workflow)
        run_id = new_run_id_fn()
        workflow_yaml = serialize_workflow_yaml(workflow)

        await save_run(
            self.db_path,
            run_id=run_id,
            workflow_name=workflow.metadata.name,
            workflow_yaml=workflow_yaml,
            inputs=inputs,
            status="pending",
        )

        task = asyncio.create_task(
            self._run_workflow(run_id=run_id, workflow=workflow, inputs=inputs, resume=False),
            name=f"flexi-run-{run_id}",
        )
        handle = RunHandle(run_id=run_id, task=task, workflow=workflow)
        async with self._lock:
            self._handles[run_id] = handle
        return handle

    async def resume_run(self, run_id: str) -> RunHandle:
        record = await get_run(self.db_path, run_id)
        if record is None:
            raise ValueError(f"run '{run_id}' not found")
        if record.status not in ("awaiting_human", "paused"):
            raise ValueError(
                f"cannot resume run in status '{record.status}'; only paused runs may be resumed"
            )
        if run_id in self._handles:
            raise ValueError(f"run '{run_id}' is already active")
        workflow = parse_workflow_yaml(record.workflow_yaml)
        # _run_workflow will flip status: awaiting_human -> warming -> running.
        task = asyncio.create_task(
            self._run_workflow(run_id=run_id, workflow=workflow, inputs=record.inputs, resume=True),
            name=f"flexi-resume-{run_id}",
        )
        handle = RunHandle(run_id=run_id, task=task, workflow=workflow)
        async with self._lock:
            self._handles[run_id] = handle
        return handle

    async def pause_run(self, run_id: str) -> bool:
        handle = self._handles.get(run_id)
        if handle is None:
            return False
        handle.pause_requested = True
        handle.task.cancel()
        return True

    async def stop_run(self, run_id: str) -> bool:
        handle = self._handles.get(run_id)
        if handle is None:
            return False
        handle.stop_requested = True
        handle.task.cancel()
        return True

    async def fork_run(self, run_id: str, checkpoint_id: str) -> RunHandle:
        """Create a new run that resumes from a specific checkpoint of an existing run."""
        record = await get_run(self.db_path, run_id)
        if record is None:
            raise ValueError(f"run '{run_id}' not found")
        workflow = parse_workflow_yaml(record.workflow_yaml)

        # Build a graph against the source thread so we can read the snapshot.
        src_ctx = self._build_tool_ctx(run_id, workflow)
        src_graph = build_graph(workflow, checkpointer=self.saver, tool_context=src_ctx)
        snapshot = await src_graph.aget_state(
            {"configurable": {"thread_id": run_id, "checkpoint_id": checkpoint_id}}
        )
        if snapshot is None or snapshot.values is None:
            raise ValueError(f"checkpoint '{checkpoint_id}' not found for run '{run_id}'")

        # Create the forked run. New thread_id, copy state into it.
        new_run_id = new_run_id_fn()
        await save_run(
            self.db_path,
            run_id=new_run_id,
            workflow_name=record.workflow_name,
            workflow_yaml=record.workflow_yaml,
            inputs={**record.inputs, "_forked_from": run_id, "_forked_at": checkpoint_id},
            status="pending",
        )
        new_ctx = self._build_tool_ctx(new_run_id, workflow)
        new_graph = build_graph(workflow, checkpointer=self.saver, tool_context=new_ctx)
        new_config = {"configurable": {"thread_id": new_run_id}}
        await new_graph.aupdate_state(new_config, snapshot.values)

        task = asyncio.create_task(
            self._run_workflow(
                run_id=new_run_id, workflow=workflow, inputs=record.inputs, resume=True
            ),
            name=f"flexi-fork-{new_run_id}",
        )
        handle = RunHandle(run_id=new_run_id, task=task, workflow=workflow)
        async with self._lock:
            self._handles[new_run_id] = handle
        return handle

    async def inject_message(self, run_id: str, content: str) -> bool:
        """Append a human message to the run's state.

        Works whether the run is currently active OR paused; the graph is
        rebuilt on demand so we always have a Runnable that can update the
        checkpointed state.
        """
        record = await get_run(self.db_path, run_id)
        if record is None:
            return False
        if record.status in ("completed", "error", "cancelled"):
            return False

        graph = self._graphs.get(run_id)
        if graph is None:
            workflow = parse_workflow_yaml(record.workflow_yaml)
            tool_ctx = self._build_tool_ctx(run_id, workflow)
            graph = build_graph(workflow, checkpointer=self.saver, tool_context=tool_ctx)

        config = {"configurable": {"thread_id": run_id}}
        await graph.aupdate_state(config, {"messages": [HumanMessage(content=content)]})

        evt = FlexiEvent(
            event_id=new_event_id(),
            run_id=run_id,
            seq=0,
            kind="human.message.injected",
            payload={"content": content},
        )
        await save_event(
            self.db_path,
            event_id=evt.event_id,
            run_id=run_id,
            seq=evt.seq,
            kind=evt.kind,
            payload=evt.payload,
        )
        await self.pubsub.publish(run_id, evt)
        return True

    # ---- internal ----

    def _build_tool_ctx(self, run_id: str, workflow: WorkflowFile) -> ToolContext:
        """Construct a ToolContext for a run, applying any workflow security overrides."""
        workspace_dir = self.workspace_root / run_id
        workspace_dir.mkdir(parents=True, exist_ok=True)
        shell_extra: frozenset[str] = frozenset()
        shell_timeout = 20
        sec = workflow.spec.security
        if sec is not None and sec.shell is not None:
            shell_extra = frozenset(sec.shell.additionalAllowlist)
            shell_timeout = sec.shell.timeoutSeconds
        return ToolContext(
            run_id=run_id,
            workspace_dir=workspace_dir,
            mcp_manager=self.mcp_manager,
            shell_allowlist=shell_extra,
            shell_timeout_seconds=shell_timeout,
        )

    async def _warm_and_flip(
        self,
        run_id: str,
        workflow: WorkflowFile,
        emit: Any,
    ) -> None:
        """Flip status to warming, pre-load Ollama models, then flip to running.

        Called on both fresh starts and resumes (since models may have been
        unloaded during a long pause). Failures are reported via the
        ``run.warming_models`` event but never abort the run — the first real
        agent call will surface a clearer error if the model is truly broken.
        """
        ollama_models = sorted(
            {
                a.model.name
                for a in workflow.spec.all_agents
                if a.model.provider == "ollama"
            }
        )
        if ollama_models:
            await update_run(self.db_path, run_id, status="warming")
            await emit("run.warming_models", {"models": ollama_models, "stage": "started"})
            results = await warm_ollama_models(ollama_models)
            await emit(
                "run.warming_models",
                {
                    "models": ollama_models,
                    "stage": "completed",
                    "results": [
                        {
                            "model": r.model,
                            "ok": r.ok,
                            "latency_ms": r.latency_ms,
                            "error": r.error,
                        }
                        for r in results
                    ],
                },
            )
        await update_run(self.db_path, run_id, status="running")

    async def _run_workflow(
        self,
        *,
        run_id: str,
        workflow: WorkflowFile,
        inputs: dict[str, Any],
        resume: bool,
    ) -> None:
        # Load the current event seq counter so resumed runs continue numbering.
        prior_record = await get_run(self.db_path, run_id)
        seq = await _last_event_seq(self.db_path, run_id)

        async def emit(kind: str, payload: dict[str, Any]) -> None:
            nonlocal seq
            seq += 1
            evt = FlexiEvent(
                event_id=new_event_id(),
                run_id=run_id,
                seq=seq,
                kind=kind,  # type: ignore[arg-type]
                payload=payload,
            )
            await save_event(
                self.db_path,
                event_id=evt.event_id,
                run_id=run_id,
                seq=evt.seq,
                kind=evt.kind,
                payload=evt.payload,
            )
            await self.pubsub.publish(run_id, evt)

        try:
            tool_ctx = self._build_tool_ctx(run_id, workflow)
            graph = build_graph(workflow, checkpointer=self.saver, tool_context=tool_ctx)
            self._graphs[run_id] = graph

            config = {"configurable": {"thread_id": run_id}}
            agent_names = {a.name for a in workflow.spec.all_agents}

            if resume:
                await emit("run.resumed", {"workflow": workflow.metadata.name})
                await self._warm_and_flip(run_id, workflow, emit)
                graph_input: Any = None  # Resume from checkpoint
            else:
                task_text = _build_task_text(inputs)
                await emit(
                    "run.started",
                    {
                        "workflow": workflow.metadata.name,
                        "entry": workflow.spec.entry,
                        "inputs": inputs,
                        "task": task_text,
                        "agents": [a.name for a in workflow.spec.all_agents],
                    },
                )
                await self._warm_and_flip(run_id, workflow, emit)
                graph_input = {"task": task_text, "messages": [], "status": "running"}

            raw_events = graph.astream_events(graph_input, config=config, version="v2")
            async for fe in translate_events(
                raw_events, run_id=run_id, seq_start=seq, agent_names=agent_names
            ):
                seq = fe.seq
                await save_event(
                    self.db_path,
                    event_id=fe.event_id,
                    run_id=run_id,
                    seq=fe.seq,
                    kind=fe.kind,
                    payload=fe.payload,
                )
                await self.pubsub.publish(run_id, fe)

            await update_run(self.db_path, run_id, status="completed")
            await emit("run.completed", {})
        except asyncio.CancelledError:
            handle = self._handles.get(run_id)
            if handle and handle.pause_requested:
                await update_run(self.db_path, run_id, status="awaiting_human")
                await emit("run.paused", {})
            else:
                await update_run(self.db_path, run_id, status="cancelled")
                await emit("run.cancelled", {})
            raise
        except Exception as e:  # noqa: BLE001
            log.error("run.error", run_id=run_id, error=str(e), exc_info=True)
            await update_run(self.db_path, run_id, status="error", error=str(e))
            await emit("run.error", {"error": str(e), "type": type(e).__name__})
        finally:
            await self.pubsub.close_topic(run_id)
            async with self._lock:
                self._handles.pop(run_id, None)
                # Keep the graph cached on pause so inject_message doesn't have
                # to rebuild it. Drop it on terminal states.
                latest = await get_run(self.db_path, run_id)
                if latest and latest.status in ("completed", "error", "cancelled"):
                    self._graphs.pop(run_id, None)


async def _last_event_seq(db_path: Path, run_id: str) -> int:
    """Largest seq stored for this run, or 0 if none."""
    import aiosqlite

    async with aiosqlite.connect(db_path) as db:
        async with db.execute(
            "SELECT COALESCE(MAX(seq), 0) FROM events WHERE run_id = ?",
            (run_id,),
        ) as cur:
            row = await cur.fetchone()
    return int(row[0]) if row else 0


def _build_task_text(inputs: dict[str, Any]) -> str:
    if not inputs:
        return ""
    if "task" in inputs:
        return str(inputs["task"])
    if len(inputs) == 1:
        return str(next(iter(inputs.values())))
    return "\n".join(f"{k}: {v}" for k, v in inputs.items())


def parse_workflow(yaml_text: str) -> WorkflowFile:
    return parse_workflow_yaml(yaml_text)
