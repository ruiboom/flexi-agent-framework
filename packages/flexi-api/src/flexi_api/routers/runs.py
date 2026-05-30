"""Run lifecycle endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from flexi_core.config import discover_workflows, load_workflow_file
from flexi_core.config.loader import parse_workflow_yaml
from flexi_core.graph.builder import build_graph
from flexi_core.persistence.db import get_run, list_runs, load_events
from flexi_core.runtime import FlexiEngine
from flexi_core.tools.registry import ToolContext

from flexi_api.deps import get_engine, get_settings_dep
from flexi_api.settings import Settings

router = APIRouter()


class StartRunBody(BaseModel):
    workflow: str = Field(..., description="Workflow metadata.name")
    inputs: dict[str, Any] = Field(default_factory=dict)


class RunSummary(BaseModel):
    run_id: str
    workflow_name: str
    status: str
    created_at: str
    updated_at: str
    error: str | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)


class RunDetail(RunSummary):
    workflow_yaml: str
    events: list[dict[str, Any]] = Field(default_factory=list)


class InjectMessageBody(BaseModel):
    content: str


class ForkBody(BaseModel):
    checkpoint_id: str


class CheckpointSummary(BaseModel):
    checkpoint_id: str
    parent_checkpoint_id: str | None = None
    created_at: str | None = None
    next_nodes: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


def _record_to_summary(record) -> RunSummary:
    return RunSummary(
        run_id=record.run_id,
        workflow_name=record.workflow_name,
        status=record.status,
        created_at=record.created_at,
        updated_at=record.updated_at,
        error=record.error,
        inputs=record.inputs,
    )


@router.post("/runs", response_model=RunSummary, status_code=201)
async def start_run(
    body: StartRunBody,
    engine: FlexiEngine = Depends(get_engine),
    settings: Settings = Depends(get_settings_dep),
):
    wf = None
    for p in discover_workflows(settings.WORKFLOWS_DIR):
        try:
            cand = load_workflow_file(p)
        except Exception:
            continue
        if cand.metadata.name == body.workflow:
            wf = cand
            break
    if wf is None:
        raise HTTPException(404, f"workflow '{body.workflow}' not found")
    handle = await engine.start_run(workflow=wf, inputs=body.inputs)
    record = await get_run(settings.DB_PATH, handle.run_id)
    if record is None:
        raise HTTPException(500, "run vanished after creation")
    return _record_to_summary(record)


@router.get("/runs", response_model=list[RunSummary])
async def list_all_runs(settings: Settings = Depends(get_settings_dep), limit: int = 100):
    records = await list_runs(settings.DB_PATH, limit=limit)
    return [_record_to_summary(r) for r in records]


@router.get("/runs/{run_id}", response_model=RunDetail)
async def get_run_detail(run_id: str, settings: Settings = Depends(get_settings_dep)):
    record = await get_run(settings.DB_PATH, run_id)
    if record is None:
        raise HTTPException(404, f"run '{run_id}' not found")
    events = await load_events(settings.DB_PATH, run_id)
    return RunDetail(
        run_id=record.run_id,
        workflow_name=record.workflow_name,
        status=record.status,
        created_at=record.created_at,
        updated_at=record.updated_at,
        error=record.error,
        inputs=record.inputs,
        workflow_yaml=record.workflow_yaml,
        events=events,
    )


@router.get("/runs/{run_id}/events")
async def get_run_events(
    run_id: str,
    after_seq: int = -1,
    settings: Settings = Depends(get_settings_dep),
):
    events = await load_events(settings.DB_PATH, run_id, after_seq=after_seq)
    return {"events": events, "run_id": run_id}


@router.post("/runs/{run_id}/pause", status_code=202)
async def pause_run(run_id: str, engine: FlexiEngine = Depends(get_engine)):
    ok = await engine.pause_run(run_id)
    if not ok:
        raise HTTPException(404, f"no active run '{run_id}' to pause")
    return {"status": "pausing"}


@router.post("/runs/{run_id}/resume", response_model=RunSummary, status_code=202)
async def resume_run(
    run_id: str,
    engine: FlexiEngine = Depends(get_engine),
    settings: Settings = Depends(get_settings_dep),
):
    try:
        await engine.resume_run(run_id)
    except ValueError as e:
        raise HTTPException(409, str(e))
    record = await get_run(settings.DB_PATH, run_id)
    if record is None:
        raise HTTPException(500, "run vanished after resume")
    return _record_to_summary(record)


@router.post("/runs/{run_id}/stop", status_code=202)
async def stop_run(run_id: str, engine: FlexiEngine = Depends(get_engine)):
    ok = await engine.stop_run(run_id)
    if not ok:
        raise HTTPException(404, f"no active run '{run_id}'")
    return {"status": "cancelling"}


@router.post("/runs/{run_id}/messages", status_code=202)
async def inject_message(
    run_id: str,
    body: InjectMessageBody,
    engine: FlexiEngine = Depends(get_engine),
):
    ok = await engine.inject_message(run_id, body.content)
    if not ok:
        raise HTTPException(409, f"run '{run_id}' is not in an injectable state")
    return {"status": "injected"}


@router.post("/runs/{run_id}/fork", response_model=RunSummary, status_code=201)
async def fork_run(
    run_id: str,
    body: ForkBody,
    engine: FlexiEngine = Depends(get_engine),
    settings: Settings = Depends(get_settings_dep),
):
    try:
        handle = await engine.fork_run(run_id, body.checkpoint_id)
    except ValueError as e:
        raise HTTPException(404, str(e))
    record = await get_run(settings.DB_PATH, handle.run_id)
    if record is None:
        raise HTTPException(500, "fork vanished after creation")
    return _record_to_summary(record)


@router.get("/runs/{run_id}/checkpoints", response_model=list[CheckpointSummary])
async def list_checkpoints(
    run_id: str,
    engine: FlexiEngine = Depends(get_engine),
    settings: Settings = Depends(get_settings_dep),
    limit: int = 50,
):
    record = await get_run(settings.DB_PATH, run_id)
    if record is None:
        raise HTTPException(404, f"run '{run_id}' not found")
    workflow = parse_workflow_yaml(record.workflow_yaml)
    workspace_dir = settings.WORKSPACE_DIR / run_id
    workspace_dir.mkdir(parents=True, exist_ok=True)
    tool_ctx = ToolContext(run_id=run_id, workspace_dir=workspace_dir)
    graph = build_graph(workflow, checkpointer=engine.saver, tool_context=tool_ctx)

    config = {"configurable": {"thread_id": run_id}}
    items: list[CheckpointSummary] = []
    async for snap in graph.aget_state_history(config):
        cfg = snap.config or {}
        cfg_inner = cfg.get("configurable") or {}
        cid = str(cfg_inner.get("checkpoint_id") or "")
        parent_cfg = (snap.parent_config or {}).get("configurable") or {}
        parent_cid = parent_cfg.get("checkpoint_id")
        items.append(
            CheckpointSummary(
                checkpoint_id=cid,
                parent_checkpoint_id=str(parent_cid) if parent_cid else None,
                created_at=getattr(snap, "created_at", None),
                next_nodes=list(getattr(snap, "next", []) or []),
                metadata=dict(getattr(snap, "metadata", {}) or {}),
            )
        )
        if len(items) >= limit:
            break
    return items
