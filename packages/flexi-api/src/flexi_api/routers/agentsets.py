"""CRUD endpoints for AgentSet files (workflows/agentsets/*.agentset.yaml)."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from flexi_core.config import (
    AgentSetFile,
    discover_agentsets,
    find_workflow_refs_to,
    save_agentset_file,
)
from flexi_core.config.loader import parse_agentset_yaml

from flexi_api.deps import get_settings_dep
from flexi_api.settings import Settings

router = APIRouter()


class AgentSetSummary(BaseModel):
    name: str
    description: str | None = None
    agent_count: int
    path: str


class AgentSetDetail(AgentSetSummary):
    yaml: str
    parsed: AgentSetFile
    raw: dict | None = None  # raw YAML dict (with $refs intact)


class AgentSetWriteBody(BaseModel):
    yaml: str


class ReferencesOut(BaseModel):
    workflows: list[str] = Field(default_factory=list)


def _slug(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "-" for c in name).strip("-").lower()


def _path(name: str, settings: Settings) -> Path:
    return settings.WORKFLOWS_DIR / "agentsets" / f"{_slug(name)}.agentset.yaml"


def _summary(path: Path, file: AgentSetFile) -> AgentSetSummary:
    return AgentSetSummary(
        name=file.metadata.name,
        description=file.metadata.description,
        agent_count=len(file.spec.agents),
        path=str(path),
    )


def _find(name: str, settings: Settings):
    for p in discover_agentsets(settings.WORKFLOWS_DIR):
        try:
            text = p.read_text(encoding="utf-8")
            f = parse_agentset_yaml(text, base_dir=p.parent)
        except Exception:
            continue
        if f.metadata.name == name:
            return p, f, text
    return None


@router.get("/agentsets", response_model=list[AgentSetSummary])
async def list_agentsets(settings: Settings = Depends(get_settings_dep)):
    out: list[AgentSetSummary] = []
    for p in discover_agentsets(settings.WORKFLOWS_DIR):
        try:
            text = p.read_text(encoding="utf-8")
            f = parse_agentset_yaml(text, base_dir=p.parent)
        except Exception:
            continue
        out.append(_summary(p, f))
    return out


@router.get("/agentsets/{name}", response_model=AgentSetDetail)
async def get_agentset(name: str, settings: Settings = Depends(get_settings_dep)):
    found = _find(name, settings)
    if not found:
        raise HTTPException(404, f"agent set '{name}' not found")
    path, file, text = found
    from flexi_core.config import load_workflow_raw

    return AgentSetDetail(
        **_summary(path, file).model_dump(),
        yaml=text,
        parsed=file,
        raw=load_workflow_raw(path) if path.exists() else None,
    )


@router.post("/agentsets", response_model=AgentSetDetail, status_code=201)
async def create_agentset(
    body: AgentSetWriteBody, settings: Settings = Depends(get_settings_dep)
):
    target = settings.WORKFLOWS_DIR / "agentsets" / "_pending.agentset.yaml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body.yaml, encoding="utf-8")
    try:
        f = parse_agentset_yaml(body.yaml, base_dir=target.parent)
    except Exception as e:
        target.unlink(missing_ok=True)
        raise HTTPException(400, f"invalid YAML or schema: {e}")
    if _find(f.metadata.name, settings):
        target.unlink(missing_ok=True)
        raise HTTPException(409, f"agent set '{f.metadata.name}' already exists")
    final = _path(f.metadata.name, settings)
    target.replace(final)
    return AgentSetDetail(
        **_summary(final, f).model_dump(),
        yaml=final.read_text(encoding="utf-8"),
        parsed=f,
        raw=__import__("flexi_core.config", fromlist=["load_workflow_raw"]).load_workflow_raw(final),
    )


@router.put("/agentsets/{name}", response_model=AgentSetDetail)
async def update_agentset(
    name: str,
    body: AgentSetWriteBody,
    settings: Settings = Depends(get_settings_dep),
):
    found = _find(name, settings)
    if not found:
        raise HTTPException(404, f"agent set '{name}' not found")
    path, _, _ = found
    try:
        f = parse_agentset_yaml(body.yaml, base_dir=path.parent)
    except Exception as e:
        raise HTTPException(400, f"invalid YAML or schema: {e}")
    if f.metadata.name != name:
        raise HTTPException(400, f"renaming via PUT is not supported")
    path.write_text(body.yaml, encoding="utf-8")
    from flexi_core.config import load_workflow_raw

    return AgentSetDetail(
        **_summary(path, f).model_dump(),
        yaml=path.read_text(encoding="utf-8"),
        parsed=f,
        raw=load_workflow_raw(path),
    )


@router.get("/agentsets/{name}/references", response_model=ReferencesOut)
async def get_refs(name: str, settings: Settings = Depends(get_settings_dep)):
    found = _find(name, settings)
    if not found:
        raise HTTPException(404, f"agent set '{name}' not found")
    path, _, _ = found
    from flexi_core.config import load_workflow_file

    wfs = find_workflow_refs_to(path, settings.WORKFLOWS_DIR)
    names: list[str] = []
    for wf in wfs:
        try:
            names.append(load_workflow_file(wf).metadata.name)
        except Exception:
            names.append(wf.stem.replace(".workflow", ""))
    return ReferencesOut(workflows=sorted(set(names)))


@router.delete("/agentsets/{name}", status_code=204)
async def delete_agentset(name: str, settings: Settings = Depends(get_settings_dep)):
    found = _find(name, settings)
    if not found:
        raise HTTPException(404, f"agent set '{name}' not found")
    path, _, _ = found
    wfs = find_workflow_refs_to(path, settings.WORKFLOWS_DIR)
    if wfs:
        from flexi_core.config import load_workflow_file

        names = []
        for wf in wfs:
            try:
                names.append(load_workflow_file(wf).metadata.name)
            except Exception:
                names.append(wf.stem.replace(".workflow", ""))
        raise HTTPException(
            409,
            {
                "detail": f"agent set '{name}' is referenced by workflows; remove those references first",
                "workflows": sorted(set(names)),
            },
        )
    path.unlink()
    return None
