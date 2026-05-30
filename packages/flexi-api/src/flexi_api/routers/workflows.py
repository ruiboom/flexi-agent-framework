"""Workflow CRUD endpoints (file-backed YAML in WORKFLOWS_DIR)."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from flexi_core.config import (
    discover_workflows,
    extract_agents_meta,
    load_workflow_file,
    load_workflow_raw,
)
from flexi_core.config.loader import (
    parse_workflow_yaml,
    save_workflow_file,
    serialize_workflow_yaml,
)
from flexi_core.config.schemas import WorkflowFile
from flexi_core.config.validator import validate_workflow

from flexi_api.deps import get_settings_dep
from flexi_api.settings import Settings

router = APIRouter()


class WorkflowSummary(BaseModel):
    name: str
    description: str | None = None
    path: str
    entry: str
    inputs: list[dict] = Field(default_factory=list)


class WorkflowDetail(BaseModel):
    name: str
    path: str
    yaml: str
    parsed: WorkflowFile
    raw: dict | None = None
    agents_meta: list[dict] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)


class WorkflowWriteBody(BaseModel):
    yaml: str


def _slug(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "-" for c in name).strip("-").lower()


def _file_for(name: str, settings: Settings) -> Path:
    return settings.WORKFLOWS_DIR / "examples" / f"{_slug(name)}.workflow.yaml"


def _summary(path: Path, wf: WorkflowFile) -> WorkflowSummary:
    return WorkflowSummary(
        name=wf.metadata.name,
        description=wf.metadata.description,
        path=str(path),
        entry=wf.spec.entry,
        inputs=[i.model_dump() for i in wf.spec.inputs],
    )


@router.get("/workflows", response_model=list[WorkflowSummary])
async def list_workflows(settings: Settings = Depends(get_settings_dep)):
    out: list[WorkflowSummary] = []
    for p in discover_workflows(settings.WORKFLOWS_DIR):
        try:
            wf = load_workflow_file(p)
        except Exception:
            continue
        out.append(_summary(p, wf))
    return out


@router.get("/workflows/{name}", response_model=WorkflowDetail)
async def get_workflow(name: str, settings: Settings = Depends(get_settings_dep)):
    for p in discover_workflows(settings.WORKFLOWS_DIR):
        try:
            wf = load_workflow_file(p)
        except Exception:
            continue
        if wf.metadata.name == name:
            issues = validate_workflow(wf)
            raw = None
            try:
                raw = load_workflow_raw(p)
            except Exception:  # noqa: BLE001
                raw = None
            return WorkflowDetail(
                name=wf.metadata.name,
                path=str(p),
                yaml=p.read_text(encoding="utf-8"),
                parsed=wf,
                raw=raw,
                agents_meta=extract_agents_meta(raw) if raw else [],
                issues=issues,
            )
    raise HTTPException(404, f"workflow '{name}' not found")


@router.post("/workflows", response_model=WorkflowDetail, status_code=201)
async def create_workflow(body: WorkflowWriteBody, settings: Settings = Depends(get_settings_dep)):
    # Resolve $refs against the directory the workflow will live in.
    target_dir = settings.WORKFLOWS_DIR / "examples"
    target_dir.mkdir(parents=True, exist_ok=True)
    try:
        wf = parse_workflow_yaml(body.yaml, base_dir=target_dir)
    except Exception as e:
        raise HTTPException(400, f"invalid YAML or schema: {e}")
    target = _file_for(wf.metadata.name, settings)
    if target.exists():
        raise HTTPException(409, f"workflow '{wf.metadata.name}' already exists")
    # Write the YAML body verbatim so $refs are preserved (model_dump would resolve).
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body.yaml, encoding="utf-8")
    issues = validate_workflow(wf)
    raw = None
    try:
        raw = load_workflow_raw(target)
    except Exception:  # noqa: BLE001
        raw = None
    return WorkflowDetail(
        name=wf.metadata.name,
        path=str(target),
        yaml=target.read_text(encoding="utf-8"),
        parsed=wf,
        raw=raw,
        agents_meta=extract_agents_meta(raw) if raw else [],
        issues=issues,
    )


@router.put("/workflows/{name}", response_model=WorkflowDetail)
async def update_workflow(
    name: str,
    body: WorkflowWriteBody,
    settings: Settings = Depends(get_settings_dep),
):
    target: Path | None = None
    for p in discover_workflows(settings.WORKFLOWS_DIR):
        try:
            wf = load_workflow_file(p)
        except Exception:
            continue
        if wf.metadata.name == name:
            target = p
            break
    if target is None:
        raise HTTPException(404, f"workflow '{name}' not found")
    try:
        wf = parse_workflow_yaml(body.yaml, base_dir=target.parent)
    except Exception as e:
        raise HTTPException(400, f"invalid YAML or schema: {e}")
    if wf.metadata.name != name:
        raise HTTPException(400, f"renaming via PUT is not supported (was '{name}', got '{wf.metadata.name}')")
    # Write the user-supplied YAML verbatim so $refs and comments are preserved.
    target.write_text(body.yaml, encoding="utf-8")
    issues = validate_workflow(wf)
    raw = None
    try:
        raw = load_workflow_raw(target)
    except Exception:  # noqa: BLE001
        raw = None
    return WorkflowDetail(
        name=wf.metadata.name,
        path=str(target),
        yaml=target.read_text(encoding="utf-8"),
        parsed=wf,
        raw=raw,
        agents_meta=extract_agents_meta(raw) if raw else [],
        issues=issues,
    )


@router.delete("/workflows/{name}", status_code=204)
async def delete_workflow(name: str, settings: Settings = Depends(get_settings_dep)):
    target: Path | None = None
    for p in discover_workflows(settings.WORKFLOWS_DIR):
        try:
            wf = load_workflow_file(p)
        except Exception:
            continue
        if wf.metadata.name == name:
            target = p
            break
    if target is None:
        raise HTTPException(404, f"workflow '{name}' not found")
    target.unlink()
    return None


@router.post("/workflows/validate")
async def validate(body: WorkflowWriteBody, settings: Settings = Depends(get_settings_dep)):
    # Validation uses the same base_dir as where the file would be saved so $refs
    # resolve correctly even before the file lands.
    base_dir = settings.WORKFLOWS_DIR / "examples"
    try:
        wf = parse_workflow_yaml(body.yaml, base_dir=base_dir)
    except Exception as e:
        return {"ok": False, "issues": [str(e)]}
    issues = validate_workflow(wf)
    return {"ok": not issues, "issues": issues}
